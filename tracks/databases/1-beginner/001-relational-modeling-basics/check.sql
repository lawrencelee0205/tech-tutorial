-- Assertions: each block raises 'FAIL: ...' if the schema doesn't enforce a rule.

INSERT INTO customers (email, name) VALUES ('ada@example.com', 'Ada'), ('linus@example.com', 'Linus');
INSERT INTO books (isbn, title, price_cents) VALUES
    ('978-0', 'Designing Data-Intensive Applications', 4500),
    ('978-1', 'The Go Programming Language', 3800);
INSERT INTO orders (customer_id) SELECT id FROM customers WHERE email = 'ada@example.com';
INSERT INTO order_items (order_id, book_id, quantity, unit_price_cents)
SELECT o.id, b.id, 2, b.price_cents FROM orders o, books b WHERE b.isbn = '978-0';

DO $$
DECLARE
    total integer;
BEGIN
    -- happy path: default status and a join to compute the order total
    IF (SELECT status FROM orders LIMIT 1) <> 'pending' THEN
        RAISE EXCEPTION 'FAIL: orders.status should default to pending';
    END IF;
    SELECT sum(oi.quantity * oi.unit_price_cents) INTO total
    FROM orders o JOIN order_items oi ON oi.order_id = o.id;
    IF total <> 9000 THEN
        RAISE EXCEPTION 'FAIL: expected order total 9000, got %', total;
    END IF;

    BEGIN
        INSERT INTO books (isbn, title, price_cents) VALUES ('978-0', 'Duplicate', 100);
        RAISE EXCEPTION 'FAIL: duplicate isbn was accepted';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;

    BEGIN
        INSERT INTO books (isbn, title, price_cents) VALUES ('978-9', 'Negative', -1);
        RAISE EXCEPTION 'FAIL: negative price was accepted';
    EXCEPTION WHEN check_violation THEN NULL;
    END;

    BEGIN
        INSERT INTO orders (customer_id) VALUES (999999);
        RAISE EXCEPTION 'FAIL: order for a missing customer was accepted';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;

    BEGIN
        UPDATE orders SET status = 'lost';
        RAISE EXCEPTION 'FAIL: unknown status was accepted';
    EXCEPTION WHEN check_violation THEN NULL;
    END;

    BEGIN
        INSERT INTO order_items (order_id, book_id, quantity, unit_price_cents)
        SELECT o.id, b.id, 0, 100 FROM orders o, books b WHERE b.isbn = '978-1';
        RAISE EXCEPTION 'FAIL: quantity 0 was accepted';
    EXCEPTION WHEN check_violation THEN NULL;
    END;

    BEGIN
        INSERT INTO order_items (order_id, book_id, quantity, unit_price_cents)
        SELECT o.id, b.id, 1, 100 FROM orders o, books b WHERE b.isbn = '978-0';
        RAISE EXCEPTION 'FAIL: same book twice in one order was accepted (use a composite primary key)';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;

    BEGIN
        DELETE FROM customers WHERE email = 'ada@example.com';
        RAISE EXCEPTION 'FAIL: deleting a customer with orders was allowed';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;

    DELETE FROM orders;
    IF EXISTS (SELECT 1 FROM order_items) THEN
        RAISE EXCEPTION 'FAIL: deleting an order should delete its items (ON DELETE CASCADE)';
    END IF;
END $$;
