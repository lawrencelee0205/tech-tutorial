ANALYZE items;

DO $$
DECLARE
    got  text;
    d    double precision;
    plan json;
BEGIN
    SELECT string_agg(title, ',' ORDER BY distance) INTO got FROM nearest_documents('[1,0,0]', 3);
    IF got IS DISTINCT FROM 'Lion,Wolf,Kitten' THEN
        RAISE EXCEPTION 'FAIL: nearest_documents([1,0,0], 3) by cosine distance should be Lion,Wolf,Kitten, got %. (Kitten,Horse cart,Bicycle means L2 distance <->.)', got;
    END IF;

    SELECT string_agg(title, ',' ORDER BY distance) INTO got FROM nearest_documents('[0,0,1]', 2);
    IF got IS DISTINCT FROM 'Pizza,Hot dog' THEN
        RAISE EXCEPTION 'FAIL: nearest_documents([0,0,1], 2) should be Pizza,Hot dog, got %', got;
    END IF;

    SELECT distance INTO d FROM nearest_documents('[5,0,0]', 1);
    IF d IS NULL OR abs(d) > 1e-6 THEN
        RAISE EXCEPTION 'FAIL: the cosine distance between [5,0,0] and Lion [10,0,0] (same direction) should be 0, got %', d;
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_index i
                   JOIN pg_class c ON c.oid = i.indexrelid
                   JOIN pg_am am ON am.oid = c.relam
                   WHERE i.indrelid = 'items'::regclass AND am.amname IN ('hnsw', 'ivfflat')) THEN
        RAISE EXCEPTION 'FAIL: no HNSW or IVFFlat index on items';
    END IF;

    -- Can that index serve a cosine nearest-neighbour query? With seq scans disabled, the
    -- planner uses a matching vector index if there is one (a small table might otherwise be
    -- seq-scanned anyway). An index scan that returns rows already ordered by distance shows
    -- an "Order By" entry; a mismatched operator class leaves you with a Sort instead.
    SET LOCAL enable_seqscan = off;
    EXECUTE $q$EXPLAIN (FORMAT JSON)
               SELECT id FROM items ORDER BY embedding <=> '[0.5,0.5,0.5,0.5,0.5,0.5,0.5,0.5]' LIMIT 10$q$
    INTO plan;
    IF plan::text NOT LIKE '%"Order By"%' THEN
        RAISE EXCEPTION 'FAIL: your index on items cannot serve ORDER BY embedding <=> ... LIMIT 10; the operator class must match <=> (vector_cosine_ops)';
    END IF;
END $$;
