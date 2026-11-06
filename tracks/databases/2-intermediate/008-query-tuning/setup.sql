-- 10k customers, 200k orders in 2024. Deterministic, so plans are the same on every run.
SELECT setseed(0.8);

CREATE TABLE customers (
    id   integer PRIMARY KEY,
    name text NOT NULL
);
INSERT INTO customers SELECT i, 'Customer ' || i FROM generate_series(1, 10000) AS i;

CREATE TABLE orders (
    id          bigint PRIMARY KEY,
    customer_id integer REFERENCES customers (id),   -- NULL = guest checkout
    created_at  timestamptz NOT NULL,
    total_cents integer NOT NULL
);
-- About 1% guest orders; customers 8001-10000 never order.
INSERT INTO orders
SELECT i,
       CASE WHEN random() < 0.01 THEN NULL ELSE 1 + (random() * 7999)::int END,
       '2024-01-01 00:00+00'::timestamptz + random() * interval '366 days',
       100 + (random() * 20000)::int
FROM generate_series(1, 200000) AS i;
