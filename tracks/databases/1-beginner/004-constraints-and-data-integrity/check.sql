-- Assertions: each block raises 'FAIL: ...' if the schema doesn't enforce a rule.
-- Explicit ids (100, 200) are used where the test needs to know them in advance.
DO $$
DECLARE
    n integer;
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_attribute a JOIN pg_type t ON t.oid = a.atttypid
        WHERE a.attrelid = 'users'::regclass AND a.attname = 'email'
          AND t.typname = 'email_address' AND t.typtype = 'd'
    ) THEN
        RAISE EXCEPTION 'FAIL: users.email should use the email_address domain';
    END IF;

    -- This whole DO block is one transaction: team first (its owner doesn't exist yet), then the owner.
    BEGIN
        INSERT INTO teams (id, name, owner_id) OVERRIDING SYSTEM VALUE VALUES (100, 'Core', 100);
    EXCEPTION WHEN foreign_key_violation THEN
        RAISE EXCEPTION 'FAIL: creating a team before its owner failed; make teams.owner_id DEFERRABLE INITIALLY DEFERRED';
    END;
    INSERT INTO users (id, team_id, email) OVERRIDING SYSTEM VALUE VALUES (100, 100, 'ada@example.com');

    -- Deferred is not "unchecked": force the check now and expect it to fail for a missing owner.
    BEGIN
        INSERT INTO teams (id, name, owner_id) OVERRIDING SYSTEM VALUE VALUES (200, 'Ghost', 999);
        SET CONSTRAINTS ALL IMMEDIATE;
        RAISE EXCEPTION 'FAIL: a team whose owner never exists was accepted';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;

    BEGIN
        INSERT INTO users (team_id, email) VALUES (NULL, 'nobody@example.com');
        RAISE EXCEPTION 'FAIL: a user without a team was accepted';
    EXCEPTION WHEN not_null_violation THEN NULL;
    END;

    BEGIN
        INSERT INTO users (team_id, email) VALUES (100, 'not-an-email');
        RAISE EXCEPTION 'FAIL: email "not-an-email" was accepted';
    EXCEPTION WHEN check_violation THEN NULL;
    END;

    INSERT INTO users (team_id, email) VALUES (100, 'grace@example.com');
    BEGIN
        INSERT INTO users (team_id, email) VALUES (100, 'Grace@Example.com');
        RAISE EXCEPTION 'FAIL: the same email in different case was accepted (make it unique on lower(email))';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;

    UPDATE users SET deleted_at = now() WHERE email = 'grace@example.com';
    BEGIN
        INSERT INTO users (team_id, email) VALUES (100, 'grace@example.com');
    EXCEPTION WHEN unique_violation THEN
        RAISE EXCEPTION 'FAIL: signing up again after a soft delete was rejected; only users WHERE deleted_at IS NULL should be unique';
    END;

    -- Bookings
    INSERT INTO bookings (room, user_id, during)
    VALUES ('Blue', 100, '[2025-01-10 10:00+00, 2025-01-10 11:00+00)');

    SELECT duration_minutes INTO n FROM bookings WHERE room = 'Blue';
    IF n IS DISTINCT FROM 60 THEN
        RAISE EXCEPTION 'FAIL: a 10:00-11:00 booking should have duration_minutes = 60, got %', n;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_attribute
                   WHERE attrelid = 'bookings'::regclass AND attname = 'duration_minutes' AND attgenerated = 's') THEN
        RAISE EXCEPTION 'FAIL: bookings.duration_minutes should be a GENERATED ALWAYS AS (...) STORED column';
    END IF;

    BEGIN
        INSERT INTO bookings (room, user_id, during)
        VALUES ('Blue', 100, '[2025-01-10 10:30+00, 2025-01-10 11:30+00)');
        RAISE EXCEPTION 'FAIL: an overlapping booking of the same room was accepted';
    EXCEPTION WHEN exclusion_violation THEN NULL;
    END;

    BEGIN
        -- back to back is fine with [) ranges, and other rooms are independent
        INSERT INTO bookings (room, user_id, during)
        VALUES ('Blue', 100, '[2025-01-10 11:00+00, 2025-01-10 12:00+00)'),
               ('Green', 100, '[2025-01-10 10:00+00, 2025-01-10 11:00+00)');
    EXCEPTION WHEN exclusion_violation THEN
        RAISE EXCEPTION 'FAIL: back-to-back bookings, or the same time in another room, were rejected';
    END;

    UPDATE bookings SET status = 'cancelled'
    WHERE room = 'Blue' AND lower(during) = '2025-01-10 10:00+00';
    BEGIN
        INSERT INTO bookings (room, user_id, during)
        VALUES ('Blue', 100, '[2025-01-10 10:15+00, 2025-01-10 10:45+00)');
    EXCEPTION WHEN exclusion_violation THEN
        RAISE EXCEPTION 'FAIL: a cancelled booking still blocks the room (add WHERE (status = ''confirmed'') to the exclusion constraint)';
    END;
END $$;
