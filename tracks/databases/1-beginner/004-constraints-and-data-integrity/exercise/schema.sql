-- A meeting-room booking app. Make the database refuse bad data.
-- Exact type, table and column names matter: check.sql uses them.

-- TODO: domain email_address
--   a text type that only accepts values shaped like name@host.tld (a simple regex is fine)

-- TODO: teams (id, name, owner_id) and users (id, team_id, email, deleted_at)
--   every user belongs to a team:  users.team_id NOT NULL, references teams
--   every team has an owner:       teams.owner_id NOT NULL, references users
--   That's a cycle: you can't insert either one first. Make teams.owner_id
--   DEFERRABLE INITIALLY DEFERRED so it is only checked at COMMIT.
--   (Create both tables first, then add that foreign key with ALTER TABLE.)
--   users.email uses the email_address domain
--   emails are unique case-insensitively, but only among users that are not soft-deleted
--   (deleted_at IS NULL), so someone can sign up again after deleting their account

-- TODO: bookings (id, room, user_id, during, status, duration_minutes)
--   room text, user_id references users, during tstzrange
--   status is 'confirmed' (default) or 'cancelled'
--   two confirmed bookings of the same room must never overlap in time (exclusion constraint);
--   cancelled bookings don't block the room
--   duration_minutes is a generated column computed from during
