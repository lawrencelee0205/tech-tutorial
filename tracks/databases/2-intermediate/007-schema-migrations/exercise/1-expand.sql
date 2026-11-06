-- Each file is one deploy step; check.sh runs them in file-name order.
-- Goal: add users.email_normalized (= lower(email)), filled for every row, kept in sync,
-- uniquely indexed and NOT NULL, without ever locking the table for long.

-- TODO: add the column email_normalized text. Nullable, no default: that's instant.
--   (Why not GENERATED ALWAYS AS (lower(email)) STORED? On a big table it rewrites
--    every row while holding an ACCESS EXCLUSIVE lock.)

-- TODO: a BEFORE INSERT OR UPDATE OF email trigger that sets NEW.email_normalized := lower(NEW.email),
--   so rows written from now on are correct and the backfill only has to fix old rows.
