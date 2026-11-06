ANALYZE customers;
ANALYZE orders;

CREATE FUNCTION plan_of(query text) RETURNS text LANGUAGE plpgsql AS $$
DECLARE
    plan json;
BEGIN
    EXECUTE 'EXPLAIN (FORMAT JSON) ' || query INTO plan;
    RETURN plan::text;
END $$;

DO $$
DECLARE
    n        bigint;
    expected bigint;
    got      bigint[];
    want     bigint[];
    p        text;
BEGIN
    SELECT count(*) INTO n FROM pg_indexes
    WHERE schemaname = 'lesson' AND tablename = 'orders' AND indexname <> 'orders_pkey';
    IF n > 2 THEN
        RAISE EXCEPTION 'FAIL: % indexes on orders; 2 is plenty (one can serve both Q1 and Q3)', n;
    END IF;

    -- Q1
    SELECT count(*) INTO expected FROM orders
    WHERE created_at >= '2024-03-01 00:00+00' AND created_at < '2024-03-02 00:00+00';
    SELECT count(*) INTO n FROM orders_on_day;
    IF n <> expected THEN
        RAISE EXCEPTION 'FAIL: orders_on_day returned % rows, expected %', n, expected;
    END IF;
    p := plan_of('SELECT * FROM orders_on_day');
    IF p NOT LIKE '%"Index Cond"%' THEN
        RAISE EXCEPTION 'FAIL: Q1 does not use an index condition (look for a Seq Scan with a Filter on an expression of created_at)';
    END IF;

    -- Q2
    SELECT count(*) INTO expected FROM customers c
    WHERE NOT EXISTS (SELECT 1 FROM orders o WHERE o.customer_id = c.id);
    SELECT count(*) INTO n FROM customers_without_orders;
    IF n <> expected THEN
        RAISE EXCEPTION 'FAIL: customers_without_orders returned % rows, expected % (what does NOT IN do when the list contains NULL?)', n, expected;
    END IF;
    p := plan_of('SELECT * FROM customers_without_orders');
    IF p !~ '"Join Type": "(Right )?Anti"' THEN
        RAISE EXCEPTION 'FAIL: Q2 is not planned as an anti join; write it with NOT EXISTS';
    END IF;

    -- Q3
    SELECT array_agg(id ORDER BY created_at DESC, id DESC) INTO want
    FROM (SELECT id, created_at FROM orders
          WHERE created_at < '2024-06-01 00:00+00'
             OR (created_at = '2024-06-01 00:00+00' AND id < 100000)
          ORDER BY created_at DESC, id DESC LIMIT 50) s;
    SELECT array_agg(id ORDER BY created_at DESC, id DESC) INTO got FROM orders_next_page;
    IF got IS DISTINCT FROM want THEN
        RAISE EXCEPTION 'FAIL: orders_next_page returns different rows than the original query';
    END IF;
    p := plan_of('SELECT * FROM orders_next_page');
    IF p ~ '"Node Type": "(Incremental )?Sort"' OR p NOT LIKE '%"Index Cond"%' THEN
        RAISE EXCEPTION 'FAIL: Q3 should read an index in order starting at the cursor (an Index Cond, and no Sort node)';
    END IF;
END $$;
