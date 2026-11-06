-- A domain is a reusable type with rules attached. Every column of this type gets the CHECK.
CREATE DOMAIN email_address AS text
    CHECK (VALUE ~ '^[^@\s]+@[^@\s]+\.[^@\s]+$');

CREATE TABLE teams (
    id       bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name     text NOT NULL,
    owner_id bigint NOT NULL
);

CREATE TABLE users (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    team_id    bigint NOT NULL REFERENCES teams (id),
    email      email_address NOT NULL,
    deleted_at timestamptz
);

-- The cycle: checked at COMMIT, so a transaction can insert the team first and its owner second.
ALTER TABLE teams ADD CONSTRAINT teams_owner_fk
    FOREIGN KEY (owner_id) REFERENCES users (id) DEFERRABLE INITIALLY DEFERRED;

-- Partial + expression unique index: unique on lower(email), but only for live users.
-- A plain UNIQUE (email) would allow 'Ada@x.com' next to 'ada@x.com' and block re-signups.
CREATE UNIQUE INDEX users_live_email_idx ON users (lower(email)) WHERE deleted_at IS NULL;

CREATE TABLE bookings (
    id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    room             text NOT NULL,
    user_id          bigint NOT NULL REFERENCES users (id),
    during           tstzrange NOT NULL,
    status           text NOT NULL DEFAULT 'confirmed' CHECK (status IN ('confirmed', 'cancelled')),
    -- Computed by the database on every write; nobody can set it to a wrong value.
    duration_minutes integer GENERATED ALWAYS AS
                     ((extract(epoch FROM upper(during) - lower(during)) / 60)::integer) STORED,
    -- No two rows with equal room AND overlapping (&&) ranges, ignoring cancelled ones.
    EXCLUDE USING gist (room WITH =, during WITH &&) WHERE (status = 'confirmed')
);
