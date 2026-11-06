DO $$
BEGIN
    IF (SELECT relkind FROM pg_class WHERE oid = 'measurements'::regclass) <> 'p' THEN
        RAISE EXCEPTION 'FAIL: measurements should be a partitioned table (PARTITION BY RANGE (recorded_at))';
    END IF;
    IF to_regclass('measurements_2025_01') IS NULL OR to_regclass('measurements_2025_02') IS NULL
       OR to_regclass('measurements_2025_03') IS NULL OR to_regclass('measurements_default') IS NULL THEN
        RAISE EXCEPTION 'FAIL: expected partitions measurements_2025_01, _2025_02, _2025_03 and measurements_default';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'measurements'::regclass AND contype = 'p') THEN
        RAISE EXCEPTION 'FAIL: measurements should have PRIMARY KEY (device_id, recorded_at)';
    END IF;
END $$;

-- 10 devices, one reading per hour, January to March 2025, plus one stray December reading.
INSERT INTO measurements (device_id, recorded_at, value)
SELECT d, ts, d * 10 + extract(hour FROM ts AT TIME ZONE 'UTC')
FROM generate_series(1, 10) AS d,
     generate_series('2025-01-01 00:00+00'::timestamptz, '2025-03-31 23:00+00', interval '1 hour') AS ts;
INSERT INTO measurements (device_id, recorded_at, value) VALUES (1, '2024-12-31 23:00+00', 0);
ANALYZE measurements;

DO $$
DECLARE
    n    bigint;
    plan json;
    p    text;
BEGIN
    SELECT count(*) INTO n FROM measurements_2025_02;
    IF n <> 6720 THEN
        RAISE EXCEPTION 'FAIL: measurements_2025_02 should hold 6720 rows (28 days x 24 h x 10 devices), got %. Check the bounds.', n;
    END IF;
    SELECT count(*) INTO n FROM measurements_default;
    IF n <> 1 THEN
        RAISE EXCEPTION 'FAIL: measurements_default should hold only the December reading, got % rows', n;
    END IF;

    -- Partition pruning: a February query must not touch January or March.
    EXECUTE $q$EXPLAIN (FORMAT JSON) SELECT avg(value) FROM measurements
               WHERE recorded_at >= '2025-02-01 00:00+00' AND recorded_at < '2025-03-01 00:00+00'$q$
    INTO plan;
    p := plan::text;
    IF p NOT LIKE '%measurements_2025_02%' OR p LIKE '%measurements_2025_01%' OR p LIKE '%measurements_2025_03%' THEN
        RAISE EXCEPTION 'FAIL: a February query should scan only measurements_2025_02 (partition pruning). Plan: %', p;
    END IF;

    -- Creating next month's partition
    IF create_month_partition('2025-04-17') IS DISTINCT FROM 'measurements_2025_04' THEN
        RAISE EXCEPTION 'FAIL: create_month_partition(''2025-04-17'') should return measurements_2025_04';
    END IF;
    PERFORM create_month_partition('2025-04-01');   -- second call must be a no-op, not an error
    -- April 30th 23:30 belongs to April; May 1st 00:00 does not (upper bounds are exclusive)
    INSERT INTO measurements (device_id, recorded_at, value) VALUES
        (1, '2025-04-15 12:00+00', 1),
        (1, '2025-04-30 23:30+00', 1),
        (1, '2025-05-01 00:00+00', 1);
    SELECT count(*) INTO n FROM measurements_2025_04;
    IF n <> 2 THEN
        RAISE EXCEPTION 'FAIL: measurements_2025_04 should cover all of April UTC, from 04-01 00:00 up to (not including) 05-01 00:00; it holds % of the 2 April test rows', n;
    END IF;
    SELECT count(*) INTO n FROM measurements_default;
    IF n <> 2 THEN
        RAISE EXCEPTION 'FAIL: the May 1st reading should go to measurements_default (no May partition yet)';
    END IF;
END $$;
