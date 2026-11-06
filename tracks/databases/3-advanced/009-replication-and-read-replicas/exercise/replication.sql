-- Exact names and signatures matter: check.sql uses them.

-- TODO: replication_lag_bytes(p_primary_lsn pg_lsn, p_replica_lsn pg_lsn) RETURNS numeric
--   how many bytes of WAL the replica still has to replay (hint: pg_wal_lsn_diff)

-- TODO: route_read(p_last_write_lsn pg_lsn, p_replica_replay_lsn pg_lsn,
--                  p_replica_lag interval, p_max_lag interval) RETURNS text
--   decides where one user's read goes: 'primary' or 'replica'
--   p_last_write_lsn:      WAL position of this user's last write (NULL = no recent write)
--   p_replica_replay_lsn:  how far the replica has replayed (NULL = replica unreachable)
--   p_replica_lag:         how far behind the replica is in time (NULL = unknown)
--   Send to the replica only when it is reachable, not lagging more than p_max_lag,
--   and has already replayed this user's last write (read-your-writes).

-- TODO: publication analytics_pub for table orders, replicating every column
--   EXCEPT customer_email (a column list: FOR TABLE orders (col, col, ...))
--   Expect a WARNING that wal_level is insufficient: this single server is not set up
--   for logical replication, and the publication is still created.
