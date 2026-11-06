DO $$
DECLARE
    got  integer[];
    n    integer;
    ok   boolean;
    v_body text;
BEGIN
    -- One session can't prove two workers don't collide, so at least insist on SKIP LOCKED.
    IF pg_get_functiondef('claim_jobs'::regproc) !~* 'skip\s+locked' THEN
        RAISE EXCEPTION 'FAIL: claim_jobs should use FOR UPDATE SKIP LOCKED, so concurrent workers neither collide nor wait';
    END IF;

    SELECT array_agg(id ORDER BY id) INTO got FROM claim_jobs('w1', 2);
    IF got IS DISTINCT FROM ARRAY[2, 5] THEN
        RAISE EXCEPTION 'FAIL: claim_jobs(''w1'', 2) should claim jobs {2,5} (highest priority first), got %', got;
    END IF;
    SELECT count(*) INTO n FROM jobs
    WHERE id IN (2, 5) AND status = 'running' AND locked_by = 'w1' AND locked_at IS NOT NULL AND attempts = 1;
    IF n <> 2 THEN
        RAISE EXCEPTION 'FAIL: claimed jobs should have status running, locked_by, locked_at and attempts = 1';
    END IF;

    SELECT array_agg(id ORDER BY id) INTO got FROM claim_jobs('w2', 10);
    IF got IS DISTINCT FROM ARRAY[1, 7] THEN
        RAISE EXCEPTION 'FAIL: a second claim should get only the remaining due jobs {1,7} (not running, done or future ones), got %', got;
    END IF;

    SELECT array_agg(id ORDER BY id) INTO got FROM claim_jobs('w3', 10);
    IF got IS NOT NULL THEN
        RAISE EXCEPTION 'FAIL: nothing is left to claim (job 4 is scheduled in the future), got %', got;
    END IF;

    -- Optimistic locking
    ok := save_document(1, 1, 'second draft');
    IF ok IS DISTINCT FROM true THEN
        RAISE EXCEPTION 'FAIL: save_document(1, 1, ...) at the current version should return true';
    END IF;
    ok := save_document(1, 1, 'stale edit');
    IF ok IS DISTINCT FROM false THEN
        RAISE EXCEPTION 'FAIL: save_document with a stale version should return false';
    END IF;
    SELECT d.body, d.version INTO v_body, n FROM documents d WHERE d.id = 1;
    IF v_body <> 'second draft' OR n <> 2 THEN
        RAISE EXCEPTION 'FAIL: document should be (second draft, version 2), got (%, %)', v_body, n;
    END IF;
END $$;
