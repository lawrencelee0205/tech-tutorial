-- LEFT JOIN keeps customers without a match. The status filter goes in ON, not WHERE:
-- a WHERE o.status = 'paid' would throw away the NULL rows and turn it back into an inner join.
-- count(o.id) counts matches only; count(*) would count 1 for Ken, who has no orders at all.
CREATE VIEW customer_paid_orders AS
SELECT c.id AS customer_id, c.name, count(o.id) AS paid_orders
FROM customers c
LEFT JOIN orders o ON o.customer_id = c.id AND o.status = 'paid'
GROUP BY c.id, c.name;

-- WHERE filters rows before grouping; HAVING filters groups after aggregation.
CREATE VIEW category_revenue AS
SELECT p.category, sum(oi.quantity * oi.unit_price_cents) AS revenue_cents
FROM orders o
JOIN order_items oi ON oi.order_id = o.id
JOIN products p ON p.id = oi.product_id
WHERE o.status = 'paid'
GROUP BY p.category
HAVING sum(oi.quantity * oi.unit_price_cents) >= 10000;

-- Aggregate items up to one row per order first, then use window functions over those rows.
-- A window function keeps every row (unlike GROUP BY) and adds a value computed over its "window".
CREATE VIEW paid_order_history AS
WITH order_totals AS (
    SELECT o.id AS order_id, o.customer_id, o.created_at,
           sum(oi.quantity * oi.unit_price_cents) AS total_cents
    FROM orders o
    JOIN order_items oi ON oi.order_id = o.id
    WHERE o.status = 'paid'
    GROUP BY o.id          -- o.customer_id and o.created_at are allowed: they depend on the primary key
)
SELECT customer_id,
       order_id,
       total_cents,
       row_number() OVER w      AS order_number,
       sum(total_cents) OVER w  AS running_total_cents
FROM order_totals
WINDOW w AS (PARTITION BY customer_id ORDER BY created_at);
