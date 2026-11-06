-- Backfill in small transactions: each batch holds row locks briefly, produces a bounded amount
-- of WAL for replicas to replay, and a failure only loses one batch. Rerunning is safe
-- (the IS NULL filter makes it idempotent).
CREATE PROCEDURE backfill_email_normalized(p_batch_size integer)
LANGUAGE plpgsql AS $$
DECLARE
    last_id bigint := 0;
    max_id  bigint;
BEGIN
    SELECT max(id) INTO max_id FROM users;
    WHILE last_id < max_id LOOP
        UPDATE users
        SET email_normalized = lower(email)
        WHERE id > last_id AND id <= last_id + p_batch_size
          AND email_normalized IS NULL;
        last_id := last_id + p_batch_size;
        COMMIT;
        -- In production: PERFORM pg_sleep(0.05); to leave room for normal traffic and replicas.
    END LOOP;
END $$;

CALL backfill_email_normalized(1000);
