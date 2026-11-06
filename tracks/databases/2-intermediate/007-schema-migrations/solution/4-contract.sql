-- NOT VALID: instant, and enforced for new writes immediately; existing rows aren't checked yet.
ALTER TABLE users ADD CONSTRAINT users_email_normalized_not_null
    CHECK (email_normalized IS NOT NULL) NOT VALID;

-- VALIDATE scans the table but only takes SHARE UPDATE EXCLUSIVE: reads and writes continue.
ALTER TABLE users VALIDATE CONSTRAINT users_email_normalized_not_null;

-- Optional: with a valid CHECK in place, SET NOT NULL skips its own full-table scan.
-- ALTER TABLE users ALTER COLUMN email_normalized SET NOT NULL;
