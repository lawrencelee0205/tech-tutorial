-- Exact function names and signatures matter: check.sql calls them.

-- TODO: claim_jobs(p_worker text, p_limit integer) RETURNS SETOF jobs
--   atomically claims up to p_limit jobs that are status = 'queued' and run_at <= now(),
--   highest priority first, then oldest run_at first
--   claimed jobs get status = 'running', locked_by = p_worker, locked_at = now(), attempts + 1
--   returns the claimed rows
--   Many workers call this at once: they must never claim the same job, and must not
--   wait on each other. Use SELECT ... FOR UPDATE SKIP LOCKED.

-- TODO: save_document(p_id integer, p_expected_version integer, p_body text) RETURNS boolean
--   optimistic locking: save only if the row is still at p_expected_version,
--   bumping version by 1; return true if saved, false if someone else saved first
