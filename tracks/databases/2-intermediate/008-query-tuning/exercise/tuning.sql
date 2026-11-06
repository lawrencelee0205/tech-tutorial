-- Three views the app uses. Each one runs, and each one has a problem.
-- Rewrite them (keep the view names and columns) and add at most 2 indexes on orders.
-- Use EXPLAIN (ANALYZE, BUFFERS) on each before and after.

-- Q1: orders placed on 2024-03-01 (UTC).
-- Problem: slow. created_at is wrapped in an expression, so no index on created_at can help.
CREATE VIEW orders_on_day AS
SELECT id, customer_id, created_at, total_cents
FROM orders
WHERE (created_at AT TIME ZONE 'UTC')::date = '2024-03-01';

-- Q2: customers who have never ordered.
-- Problem: returns no rows at all. Why? (Hint: guest orders.)
CREATE VIEW customers_without_orders AS
SELECT id, name
FROM customers
WHERE id NOT IN (SELECT customer_id FROM orders);

-- Q3: the next page of the order list, newest first, after the last row the user saw:
-- (created_at = 2024-06-01 00:00 UTC, id = 100000).
-- Problem: correct, but can't use an index to jump straight to the cursor.
CREATE VIEW orders_next_page AS
SELECT id, customer_id, created_at, total_cents
FROM orders
WHERE created_at < '2024-06-01 00:00+00'
   OR (created_at = '2024-06-01 00:00+00' AND id < 100000)
ORDER BY created_at DESC, id DESC
LIMIT 50;

-- TODO: index(es) on orders
