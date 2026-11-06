-- One index serves Q1 (range on created_at) and Q3 (ordered by created_at, id).
CREATE INDEX orders_created_id_idx ON orders (created_at, id);

-- Q1: a "sargable" range on the bare column. Same rows, and the index can find them.
CREATE VIEW orders_on_day AS
SELECT id, customer_id, created_at, total_cents
FROM orders
WHERE created_at >= '2024-03-01 00:00+00'
  AND created_at <  '2024-03-02 00:00+00';

-- Q2: NOT IN returns NULL (not true) for every customer once the subquery contains a NULL.
-- NOT EXISTS has no NULL trap, and the planner turns it into an anti join.
CREATE VIEW customers_without_orders AS
SELECT c.id, c.name
FROM customers c
WHERE NOT EXISTS (SELECT 1 FROM orders o WHERE o.customer_id = c.id);

-- Q3: keyset pagination with a row comparison. The index on (created_at, id) is read
-- backwards from the cursor, stopping after 50 rows: no sort, no OFFSET.
CREATE VIEW orders_next_page AS
SELECT id, customer_id, created_at, total_cents
FROM orders
WHERE (created_at, id) < ('2024-06-01 00:00+00'::timestamptz, 100000)
ORDER BY created_at DESC, id DESC
LIMIT 50;
