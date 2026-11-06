-- Bookstore schema. Runs inside the "lesson" schema; check.sql tests it.
-- customers is done as an example. Write the other three tables.

CREATE TABLE customers (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email      text NOT NULL UNIQUE,
    name       text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

-- TODO: books (id, isbn, title, price_cents)
--   isbn unique, price can't be negative

-- TODO: orders (id, customer_id, status, created_at)
--   must belong to an existing customer; a customer with orders can't be deleted
--   status is one of pending / paid / shipped / cancelled, default pending

-- TODO: order_items (order_id, book_id, quantity, unit_price_cents)
--   one row per book per order; deleting an order deletes its items
--   quantity > 0; unit price copied from the book at purchase time, not negative
