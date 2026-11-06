-- A tiny shop. Small on purpose: you can check every answer by hand.
CREATE TABLE customers (
    id   integer PRIMARY KEY,
    name text NOT NULL
);

CREATE TABLE products (
    id          integer PRIMARY KEY,
    title       text NOT NULL,
    category    text NOT NULL,
    price_cents integer NOT NULL
);

CREATE TABLE orders (
    id          integer PRIMARY KEY,
    customer_id integer NOT NULL REFERENCES customers (id),
    status      text NOT NULL CHECK (status IN ('paid', 'cancelled')),
    created_at  timestamptz NOT NULL
);

CREATE TABLE order_items (
    order_id         integer NOT NULL REFERENCES orders (id),
    product_id       integer NOT NULL REFERENCES products (id),
    quantity         integer NOT NULL,
    unit_price_cents integer NOT NULL,
    PRIMARY KEY (order_id, product_id)
);

INSERT INTO customers VALUES (1, 'Ada'), (2, 'Linus'), (3, 'Grace'), (4, 'Ken');

INSERT INTO products VALUES
    (1, 'Keyboard',    'hardware',  5000),
    (2, 'Mouse',       'hardware',  2000),
    (3, 'IDE license', 'software', 12000),
    (4, 'Sticker',     'merch',      300),
    (5, 'Monitor',     'hardware', 30000);

INSERT INTO orders VALUES
    (1, 1, 'paid',      '2024-01-05 10:00+00'),
    (2, 1, 'paid',      '2024-02-10 10:00+00'),
    (3, 1, 'cancelled', '2024-03-01 10:00+00'),
    (4, 2, 'paid',      '2024-01-20 10:00+00'),
    (5, 3, 'cancelled', '2024-02-15 10:00+00'),
    (6, 2, 'paid',      '2024-03-05 10:00+00');

INSERT INTO order_items VALUES
    (1, 1,  1,  5000), (1, 2, 2, 2000),
    (2, 3,  1, 12000),
    (3, 5,  1, 30000),
    (4, 4, 10,   300), (4, 2, 1, 2000),
    (5, 1,  1,  5000),
    (6, 3,  1, 12000), (6, 4, 2,  300);
