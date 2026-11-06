-- Expand: a nullable column without a default only changes the catalog. Instant at any size.
-- Still set a lock_timeout: even an instant ALTER needs ACCESS EXCLUSIVE for a moment, and if it
-- queues behind a long transaction, every query on the table queues behind *it*.
SET lock_timeout = '3s';
ALTER TABLE users ADD COLUMN email_normalized text;
RESET lock_timeout;

-- New and changed rows are correct from now on.
CREATE FUNCTION users_set_email_normalized() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    NEW.email_normalized := lower(NEW.email);
    RETURN NEW;
END $$;

CREATE TRIGGER users_email_normalized
    BEFORE INSERT OR UPDATE OF email ON users
    FOR EACH ROW EXECUTE FUNCTION users_set_email_normalized();
