CREATE FUNCTION dead_tuples(p_table regclass) RETURNS bigint
LANGUAGE sql AS $$
    SELECT dead_tuple_count FROM pgstattuple(p_table);
$$;

-- WAL records are inserted as statements run, before COMMIT, so the insert LSN moves at once.
CREATE FUNCTION wal_bytes(p_sql text) RETURNS numeric
LANGUAGE plpgsql AS $$
DECLARE
    start_lsn pg_lsn := pg_current_wal_insert_lsn();
BEGIN
    EXECUTE p_sql;
    RETURN pg_wal_lsn_diff(pg_current_wal_insert_lsn(), start_lsn);
END $$;

-- pg_stat_user_tables is approximate and updated asynchronously; good for trends and alerts,
-- not for exact counts (use pgstattuple for that, which reads the whole table).
CREATE VIEW vacuum_status AS
SELECT relname,
       n_live_tup,
       n_dead_tup,
       round(100.0 * n_dead_tup / nullif(n_live_tup + n_dead_tup, 0), 1) AS dead_pct,
       greatest(last_vacuum, last_autovacuum) AS last_vacuumed   -- greatest() ignores NULLs
FROM pg_stat_user_tables
WHERE schemaname = 'lesson';
