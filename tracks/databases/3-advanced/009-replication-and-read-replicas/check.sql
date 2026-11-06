DO $$
DECLARE
    before_lsn pg_lsn;
    cols       name[];
    r          record;
BEGIN
    -- LSN arithmetic: an LSN is a byte position in the WAL stream, written as two hex halves.
    IF replication_lag_bytes('0/3000000', '0/2000000') IS DISTINCT FROM 16777216 THEN
        RAISE EXCEPTION 'FAIL: replication_lag_bytes(0/3000000, 0/2000000) should be 16777216 (16 MB)';
    END IF;
    IF replication_lag_bytes('1/0', '0/FF000000') IS DISTINCT FROM 16777216 THEN
        RAISE EXCEPTION 'FAIL: replication_lag_bytes(1/0, 0/FF000000) should be 16777216 (the part before / is the high 32 bits)';
    END IF;

    before_lsn := pg_current_wal_insert_lsn();
    INSERT INTO orders (id, customer_email, status, total_cents) VALUES (3, 'grace@example.com', 'paid', 1200);
    IF replication_lag_bytes(pg_current_wal_insert_lsn(), before_lsn) <= 0 THEN
        RAISE EXCEPTION 'FAIL: an INSERT should move the WAL position forward';
    END IF;

    -- Routing table: (last write, replica replayed, replica lag, max lag) -> expected
    FOR r IN SELECT * FROM (VALUES
        (NULL::pg_lsn,       '0/5000000'::pg_lsn, interval '1 second',  'replica', 'no recent write, healthy replica'),
        ('0/4000000',        '0/5000000',         interval '1 second',  'replica', 'replica already replayed the write'),
        ('0/5000000',        '0/5000000',         interval '0',         'replica', 'replica exactly at the write'),
        ('0/6000000',        '0/5000000',         interval '1 second',  'primary', 'replica has not replayed the user''s write (read-your-writes)'),
        (NULL,               '0/5000000',         interval '30 seconds','primary', 'replica lags more than max lag'),
        (NULL,               NULL,                NULL,                 'primary', 'replica unreachable (NULL replay LSN and lag)')
    ) AS t(last_write, replayed, lag, expected, why)
    LOOP
        IF route_read(r.last_write, r.replayed, r.lag, interval '5 seconds') IS DISTINCT FROM r.expected THEN
            RAISE EXCEPTION 'FAIL: route_read(%, %, %, 5s) should be % (%), got %',
                r.last_write, r.replayed, r.lag, r.expected, r.why,
                route_read(r.last_write, r.replayed, r.lag, interval '5 seconds');
        END IF;
    END LOOP;

    SELECT attnames INTO cols FROM pg_publication_tables
    WHERE pubname = 'analytics_pub' AND schemaname = 'lesson' AND tablename = 'orders';
    IF NOT FOUND THEN
        RAISE EXCEPTION 'FAIL: publication analytics_pub should include table orders';
    END IF;
    IF 'customer_email' = ANY (cols) THEN
        RAISE EXCEPTION 'FAIL: analytics_pub publishes customer_email; use a column list without it';
    END IF;
    IF NOT cols @> ARRAY['id', 'status', 'total_cents', 'created_at']::name[] THEN
        RAISE EXCEPTION 'FAIL: analytics_pub should publish id, status, total_cents and created_at, got %', cols;
    END IF;
END $$;
