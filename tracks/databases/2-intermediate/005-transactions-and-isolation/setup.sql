-- A toy bank. Deliberately no CHECK (balance_cents >= 0): your function has to get it right.
-- (In a real system add the CHECK too, as a second line of defense.)
CREATE TABLE accounts (
    id            bigint PRIMARY KEY,
    owner         text NOT NULL,
    balance_cents bigint NOT NULL
);
INSERT INTO accounts VALUES (1, 'Ada', 10000), (2, 'Linus', 5000), (3, 'Grace', 0);

-- A batch of transfers to apply. Some of them are bad.
CREATE TABLE pending_transfers (
    id           integer PRIMARY KEY,
    from_id      bigint NOT NULL,
    to_id        bigint NOT NULL,
    amount_cents bigint NOT NULL
);
INSERT INTO pending_transfers VALUES
    (1, 1,  2, 2000),   -- ok
    (2, 3,  1,  500),   -- Grace has no money (yet)
    (3, 2, 99,  100),   -- account 99 doesn't exist
    (4, 2,  3, 3000);   -- ok

CREATE TABLE transfer_errors (
    transfer_id integer NOT NULL,
    message     text NOT NULL
);

-- For the two-terminal experiment in the README (not used by the check).
CREATE TABLE on_call (
    doctor  text PRIMARY KEY,
    on_duty boolean NOT NULL
);
INSERT INTO on_call VALUES ('alice', true), ('bob', true);
