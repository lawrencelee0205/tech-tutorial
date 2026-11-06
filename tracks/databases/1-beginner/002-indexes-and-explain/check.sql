ANALYZE events;

CREATE FUNCTION uses_index(query text) RETURNS boolean LANGUAGE plpgsql AS $$
DECLARE
    plan json;
BEGIN
    EXECUTE 'EXPLAIN (FORMAT JSON) ' || query INTO plan;
    RETURN plan::text LIKE '%Index Scan%' OR plan::text LIKE '%Index Only Scan%';
END $$;

DO $$
DECLARE
    q1 text := $q$SELECT * FROM events WHERE user_id = 42 ORDER BY created_at DESC LIMIT 20$q$;
    q2 text := $q$SELECT count(*) FROM events WHERE kind = 'purchase' AND created_at >= now() - interval '1 day'$q$;
    q3 text := $q$SELECT * FROM events WHERE payload ->> 'country' = 'NZ'$q$;
    n integer;
BEGIN
    SELECT count(*) INTO n FROM pg_indexes
    WHERE schemaname = 'lesson' AND tablename = 'events' AND indexname <> 'events_pkey';
    IF n > 3 THEN
        RAISE EXCEPTION 'FAIL: % indexes on events; 3 is enough (every index slows down writes)', n;
    END IF;
    IF NOT uses_index(q1) THEN RAISE EXCEPTION 'FAIL: Q1 does not use an index'; END IF;
    IF NOT uses_index(q2) THEN RAISE EXCEPTION 'FAIL: Q2 does not use an index'; END IF;
    IF NOT uses_index(q3) THEN RAISE EXCEPTION 'FAIL: Q3 does not use an index'; END IF;
END $$;
