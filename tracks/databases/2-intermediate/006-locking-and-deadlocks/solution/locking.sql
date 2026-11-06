-- The subquery picks and row-locks the jobs; SKIP LOCKED makes it skip rows that another
-- worker's open transaction has already locked instead of queueing behind it.
-- The outer UPDATE marks them, so the claim is a single atomic statement.
CREATE FUNCTION claim_jobs(p_worker text, p_limit integer) RETURNS SETOF jobs
LANGUAGE sql AS $$
    UPDATE jobs
    SET status    = 'running',
        locked_by = p_worker,
        locked_at = now(),
        attempts  = attempts + 1
    WHERE id IN (
        SELECT id FROM jobs
        WHERE status = 'queued' AND run_at <= now()
        ORDER BY priority DESC, run_at
        LIMIT p_limit
        FOR UPDATE SKIP LOCKED
    )
    RETURNING *;
$$;

-- No lock is held while the user edits; the version check at save time detects conflicts.
-- false = "someone else changed it, reload and merge", which the app shows to the user.
CREATE FUNCTION save_document(p_id integer, p_expected_version integer, p_body text) RETURNS boolean
LANGUAGE plpgsql AS $$
BEGIN
    UPDATE documents
    SET body = p_body, version = version + 1
    WHERE id = p_id AND version = p_expected_version;
    RETURN FOUND;
END $$;
