DO $$
DECLARE
    n     integer;
    valid boolean;
    uniq  boolean;
BEGIN
    -- New writes after the migration must be correct without the app doing anything.
    BEGIN
        INSERT INTO users (name, email) VALUES ('New', 'New.Person@Example.COM');
        UPDATE users SET email = 'Changed@Example.com' WHERE id = 1;
    EXCEPTION WHEN check_violation OR not_null_violation THEN
        RAISE EXCEPTION 'FAIL: a new or updated user got no email_normalized; a trigger should set it on INSERT and UPDATE OF email';
    END;

    SELECT count(*) INTO n FROM users WHERE email_normalized IS DISTINCT FROM lower(email);
    IF n > 0 THEN
        RAISE EXCEPTION 'FAIL: % users have email_normalized <> lower(email) (backfill + trigger should cover every row)', n;
    END IF;

    -- Every committed transaction has its own id, stored in each row it wrote (xmin).
    -- One big UPDATE = 1 distinct xmin; batches of 1000 over 20k rows = about 20.
    SELECT count(DISTINCT xmin::text) INTO n FROM users WHERE id BETWEEN 2 AND 20000;
    IF n < 10 THEN
        RAISE EXCEPTION 'FAIL: the 20k old rows were written by only % transaction(s); backfill in batches of 1000 with a COMMIT per batch', n;
    END IF;

    SELECT i.indisvalid, i.indisunique INTO valid, uniq
    FROM pg_index i
    WHERE i.indexrelid = to_regclass('users_email_normalized_idx')
      AND i.indrelid = 'users'::regclass;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'FAIL: index users_email_normalized_idx on users is missing';
    END IF;
    IF NOT valid THEN
        RAISE EXCEPTION 'FAIL: users_email_normalized_idx is INVALID (a failed CONCURRENTLY build); drop it and rebuild';
    END IF;
    IF NOT uniq THEN
        RAISE EXCEPTION 'FAIL: users_email_normalized_idx should be UNIQUE';
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                   WHERE conrelid = 'users'::regclass AND conname = 'users_email_normalized_not_null'
                     AND contype = 'c' AND convalidated)
       AND NOT EXISTS (SELECT 1 FROM pg_attribute
                       WHERE attrelid = 'users'::regclass AND attname = 'email_normalized' AND attnotnull) THEN
        RAISE EXCEPTION 'FAIL: add CHECK constraint users_email_normalized_not_null and VALIDATE it';
    END IF;

    BEGIN
        UPDATE users SET email_normalized = NULL WHERE id = 2;
        RAISE EXCEPTION 'FAIL: email_normalized could be set to NULL';
    EXCEPTION WHEN check_violation OR not_null_violation THEN NULL;
    END;
END $$;
