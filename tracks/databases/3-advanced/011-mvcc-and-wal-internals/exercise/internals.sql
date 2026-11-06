-- Exact names and signatures matter: check.sql uses them.

-- TODO: dead_tuples(p_table regclass) RETURNS bigint
--   the number of dead tuples in the table right now: the dead_tuple_count column of pgstattuple(p_table)

-- TODO: wal_bytes(p_sql text) RETURNS numeric
--   runs p_sql (EXECUTE) and returns how many bytes of WAL it generated:
--   pg_current_wal_insert_lsn() before and after, diffed with pg_wal_lsn_diff.
--   (Use the *insert* LSN: pg_current_wal_lsn() only moves once WAL is written out to disk.)

-- TODO: view vacuum_status (relname, n_live_tup, n_dead_tup, dead_pct, last_vacuumed)
--   from pg_stat_user_tables, only tables in schema 'lesson'
--   dead_pct = n_dead_tup as a percentage of (n_live_tup + n_dead_tup), rounded to 1 decimal,
--              NULL when both are 0 (no division-by-zero error!)
--   last_vacuumed = the later of last_vacuum and last_autovacuum
