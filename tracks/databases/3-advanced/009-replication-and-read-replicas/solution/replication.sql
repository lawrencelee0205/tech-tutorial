CREATE FUNCTION replication_lag_bytes(p_primary_lsn pg_lsn, p_replica_lsn pg_lsn) RETURNS numeric
LANGUAGE sql IMMUTABLE AS $$
    SELECT pg_wal_lsn_diff(p_primary_lsn, p_replica_lsn);
$$;

-- When in doubt, read from the primary: a stale read is a correctness bug,
-- an extra query on the primary is only a capacity question.
CREATE FUNCTION route_read(p_last_write_lsn pg_lsn, p_replica_replay_lsn pg_lsn,
                           p_replica_lag interval, p_max_lag interval) RETURNS text
LANGUAGE plpgsql IMMUTABLE AS $$
BEGIN
    IF p_replica_replay_lsn IS NULL OR p_replica_lag IS NULL THEN
        RETURN 'primary';          -- replica down or state unknown
    END IF;
    IF p_replica_lag > p_max_lag THEN
        RETURN 'primary';          -- too stale for anybody
    END IF;
    IF p_last_write_lsn IS NOT NULL AND p_replica_replay_lsn < p_last_write_lsn THEN
        RETURN 'primary';          -- replica hasn't replayed this user's write yet
    END IF;
    RETURN 'replica';
END $$;

-- Column list (Postgres 15+): customer_email never leaves this server.
-- id must stay in the list: it's the replica identity used to apply UPDATEs and DELETEs.
CREATE PUBLICATION analytics_pub FOR TABLE orders (id, status, total_cents, created_at);
