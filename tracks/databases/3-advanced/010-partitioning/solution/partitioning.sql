-- A partitioned table holds no rows itself; it routes them to partitions by recorded_at.
-- Unique constraints (including the primary key) must contain the partition key,
-- because each partition can only enforce uniqueness on its own rows.
CREATE TABLE measurements (
    device_id   integer          NOT NULL,
    recorded_at timestamptz      NOT NULL,
    value       double precision NOT NULL,
    PRIMARY KEY (device_id, recorded_at)
) PARTITION BY RANGE (recorded_at);

CREATE TABLE measurements_2025_01 PARTITION OF measurements
    FOR VALUES FROM ('2025-01-01 00:00+00') TO ('2025-02-01 00:00+00');
CREATE TABLE measurements_2025_02 PARTITION OF measurements
    FOR VALUES FROM ('2025-02-01 00:00+00') TO ('2025-03-01 00:00+00');
CREATE TABLE measurements_2025_03 PARTITION OF measurements
    FOR VALUES FROM ('2025-03-01 00:00+00') TO ('2025-04-01 00:00+00');

-- Catches rows outside every range instead of failing the INSERT. Keep it (nearly) empty:
-- a new partition whose range has rows in the default can't be created until you move them.
CREATE TABLE measurements_default PARTITION OF measurements DEFAULT;

-- Run ahead of time (e.g. from a daily cron or pg_partman) so next month's partition always exists.
CREATE FUNCTION create_month_partition(p_month date) RETURNS text
LANGUAGE plpgsql AS $$
DECLARE
    month_start timestamp := date_trunc('month', p_month::timestamp);
    part_name   text      := 'measurements_' || to_char(month_start, 'YYYY_MM');
BEGIN
    EXECUTE format(
        'CREATE TABLE IF NOT EXISTS %I PARTITION OF measurements FOR VALUES FROM (%L) TO (%L)',
        part_name,
        month_start AT TIME ZONE 'UTC',                         -- timestamptz, midnight UTC
        (month_start + interval '1 month') AT TIME ZONE 'UTC');
    RETURN part_name;
END $$;
