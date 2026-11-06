-- 20k users. The app now needs case-insensitive email lookups, and today that's a seq scan
-- on lower(email). Pretend this table has 200M rows and takes traffic the whole time.
CREATE TABLE users (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name       text NOT NULL,
    email      text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

INSERT INTO users (name, email)
SELECT 'User ' || i, 'User' || i || '@Example.com'
FROM generate_series(1, 20000) AS i;
