-- TODO: PROCEDURE backfill_email_normalized(p_batch_size integer)
--   fill email_normalized for existing rows in batches of p_batch_size ids,
--   with a COMMIT after every batch (procedures may COMMIT, functions may not).
--   Walk the primary key: WHERE id > last_id AND id <= last_id + p_batch_size.

-- TODO: run it with batches of 1000:
-- CALL backfill_email_normalized(1000);
