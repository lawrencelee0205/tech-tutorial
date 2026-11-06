CREATE FUNCTION transfer(p_from bigint, p_to bigint, p_amount bigint) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
    IF p_amount <= 0 THEN
        RAISE EXCEPTION 'amount must be positive, got %', p_amount;
    END IF;

    -- Check and change in ONE statement. Under READ COMMITTED, if another transaction
    -- changed this row meanwhile, Postgres waits for it, then re-checks the WHERE
    -- against the new balance. A SELECT-then-UPDATE in app code can't do that.
    UPDATE accounts SET balance_cents = balance_cents - p_amount
    WHERE id = p_from AND balance_cents >= p_amount;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'account % does not exist or has less than % cents', p_from, p_amount;
    END IF;

    UPDATE accounts SET balance_cents = balance_cents + p_amount
    WHERE id = p_to;
    IF NOT FOUND THEN
        -- The error aborts the whole statement, so the debit above is undone too.
        RAISE EXCEPTION 'account % does not exist', p_to;
    END IF;
END $$;

CREATE FUNCTION apply_pending_transfers() RETURNS integer
LANGUAGE plpgsql AS $$
DECLARE
    t       pending_transfers%ROWTYPE;
    applied integer := 0;
BEGIN
    FOR t IN SELECT * FROM pending_transfers ORDER BY id LOOP
        BEGIN   -- savepoint
            PERFORM transfer(t.from_id, t.to_id, t.amount_cents);
            applied := applied + 1;
        EXCEPTION WHEN OTHERS THEN   -- rolled back to the savepoint: this transfer left no trace
            INSERT INTO transfer_errors (transfer_id, message) VALUES (t.id, SQLERRM);
        END;
    END LOOP;
    RETURN applied;
END $$;
