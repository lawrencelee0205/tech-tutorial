-- Publications belong to the whole database, not to the lesson schema,
-- so DROP SCHEMA doesn't remove the one from a previous run.
DROP PUBLICATION IF EXISTS analytics_pub;

CREATE TABLE orders (
    id             bigint PRIMARY KEY,
    customer_email text NOT NULL,      -- personal data: must not be copied to the analytics database
    status         text NOT NULL,
    total_cents    integer NOT NULL,
    created_at     timestamptz NOT NULL DEFAULT now()
);
INSERT INTO orders (id, customer_email, status, total_cents) VALUES
    (1, 'ada@example.com',   'paid', 4500),
    (2, 'linus@example.com', 'paid', 3800);
