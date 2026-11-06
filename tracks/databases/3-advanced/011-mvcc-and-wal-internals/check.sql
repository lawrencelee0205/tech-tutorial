DO $$
DECLARE
    n bigint;
BEGIN
    n := dead_tuples('accounts');
    IF n IS DISTINCT FROM 0 THEN
        RAISE EXCEPTION 'FAIL: a freshly loaded table has no dead tuples, dead_tuples(''accounts'') returned %', n;
    END IF;
END $$;

-- An UPDATE never changes a row in place: it writes a new version and marks the old one dead.
UPDATE accounts SET balance = balance + 1;
UPDATE accounts SET balance = balance + 1;

DO $$
DECLARE
    n bigint;
BEGIN
    n := dead_tuples('accounts');
    IF n IS DISTINCT FROM 10 THEN
        RAISE EXCEPTION 'FAIL: two UPDATEs of 5 rows leave 10 dead row versions, dead_tuples returned %', n;
    END IF;
END $$;

VACUUM accounts;

DO $$
DECLARE
    n bigint;
BEGIN
    n := dead_tuples('accounts');
    IF n IS DISTINCT FROM 0 THEN
        RAISE EXCEPTION 'FAIL: after VACUUM, dead_tuples(''accounts'') is % instead of 0. If your function is right, another session is holding an old snapshot (a psql left in an open transaction?), so VACUUM may not remove anything yet.', n;
    END IF;
END $$;

DO $$
DECLARE
    logged   numeric;
    unlogged numeric;
BEGIN
    logged   := wal_bytes('UPDATE events_logged SET n = n + 1');
    unlogged := wal_bytes('UPDATE events_unlogged SET n = n + 1');
    IF (SELECT sum(n) FROM events_logged) <> 10000 THEN
        RAISE EXCEPTION 'FAIL: wal_bytes() should actually run the statement it measures';
    END IF;
    IF logged IS NULL OR logged < 100000 THEN
        RAISE EXCEPTION 'FAIL: updating 10k logged rows writes well over 100 kB of WAL, measured % bytes (use pg_current_wal_insert_lsn)', logged;
    END IF;
    IF unlogged > logged / 10 THEN
        RAISE EXCEPTION 'FAIL: the UNLOGGED update measured % bytes vs % logged; it should be close to 0', unlogged, logged;
    END IF;
    RAISE NOTICE 'WAL for updating 10k rows: logged table % bytes, unlogged table % bytes', logged, unlogged;
END $$;

CREATE TABLE never_touched (id integer);

DO $$
DECLARE
    r record;
BEGIN
    BEGIN
        PERFORM relname, n_live_tup, n_dead_tup, dead_pct, last_vacuumed FROM vacuum_status;
    EXCEPTION WHEN division_by_zero THEN
        RAISE EXCEPTION 'FAIL: vacuum_status divides by zero for a table with no rows (never_touched); use nullif(..., 0)';
    END;
    SELECT * INTO r FROM vacuum_status WHERE relname = 'never_touched';
    IF NOT FOUND THEN
        RAISE EXCEPTION 'FAIL: vacuum_status should list every table in schema lesson';
    END IF;
    IF r.dead_pct IS NOT NULL THEN
        RAISE EXCEPTION 'FAIL: dead_pct should be NULL for a table with no live or dead tuples, got %', r.dead_pct;
    END IF;
    IF EXISTS (SELECT 1 FROM vacuum_status WHERE dead_pct < 0 OR dead_pct > 100) THEN
        RAISE EXCEPTION 'FAIL: dead_pct should be a percentage between 0 and 100';
    END IF;
    IF (SELECT count(*) FROM vacuum_status) <> (SELECT count(*) FROM pg_stat_user_tables WHERE schemaname = 'lesson') THEN
        RAISE EXCEPTION 'FAIL: vacuum_status should contain exactly the tables of schema lesson';
    END IF;
END $$;
