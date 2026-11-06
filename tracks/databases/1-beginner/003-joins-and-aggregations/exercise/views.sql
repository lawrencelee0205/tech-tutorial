-- Write three views over the shop data in setup.sql. Only PAID orders count as sales.
-- Exact view and column names matter: check.sql reads them.

-- TODO: customer_paid_orders (customer_id, name, paid_orders)
--   one row per customer, INCLUDING customers with no paid orders (paid_orders = 0)

-- TODO: category_revenue (category, revenue_cents)
--   revenue = sum(quantity * unit_price_cents) over paid orders, per product category
--   only categories with at least 10000 cents of revenue

-- TODO: paid_order_history (customer_id, order_id, total_cents, order_number, running_total_cents)
--   one row per paid order
--   order_number: 1 for the customer's first paid order (by created_at), 2 for the next, ...
--   running_total_cents: that customer's total spend up to and including this order
