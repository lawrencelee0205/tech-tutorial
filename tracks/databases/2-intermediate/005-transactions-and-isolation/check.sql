-- raises(sql): did running sql throw an error? (A missing function is not a pass.)
CREATE FUNCTION raises(sql text) RETURNS boolean LANGUAGE plpgsql AS $$
BEGIN
    EXECUTE sql;
    RETURN false;
EXCEPTION
    WHEN undefined_function THEN RAISE;
    WHEN OTHERS THEN RETURN true;
END $$;

DO $$
DECLARE
    bal bigint[];
    ids integer[];
    n   integer;
BEGIN
    PERFORM transfer(1, 2, 1000);
    SELECT array_agg(balance_cents ORDER BY id) INTO bal FROM accounts;
    IF bal IS DISTINCT FROM ARRAY[9000, 6000, 0]::bigint[] THEN
        RAISE EXCEPTION 'FAIL: after transfer(1, 2, 1000) balances should be {9000,6000,0}, got %', bal;
    END IF;

    IF NOT raises('SELECT transfer(3, 1, 500)') THEN
        RAISE EXCEPTION 'FAIL: transfer(3, 1, 500) should raise: Grace has 0 cents';
    END IF;
    IF NOT raises('SELECT transfer(1, 99, 100)') THEN
        RAISE EXCEPTION 'FAIL: transfer(1, 99, 100) should raise: account 99 does not exist';
    END IF;
    IF NOT raises('SELECT transfer(1, 2, -500)') THEN
        RAISE EXCEPTION 'FAIL: transfer(1, 2, -500) should raise: a negative amount moves money the wrong way';
    END IF;

    SELECT array_agg(balance_cents ORDER BY id) INTO bal FROM accounts;
    IF bal IS DISTINCT FROM ARRAY[9000, 6000, 0]::bigint[] THEN
        RAISE EXCEPTION 'FAIL: failed transfers must not change any balance (all or nothing), got %', bal;
    END IF;

    -- Batch with savepoints
    UPDATE accounts SET balance_cents = CASE id WHEN 1 THEN 10000 WHEN 2 THEN 5000 ELSE 0 END;
    n := apply_pending_transfers();
    IF n IS DISTINCT FROM 2 THEN
        RAISE EXCEPTION 'FAIL: apply_pending_transfers() should return 2 (transfers 1 and 4 succeed), got %', n;
    END IF;
    SELECT array_agg(balance_cents ORDER BY id) INTO bal FROM accounts;
    IF bal IS DISTINCT FROM ARRAY[8000, 4000, 3000]::bigint[] THEN
        RAISE EXCEPTION 'FAIL: after the batch, balances should be {8000,4000,3000}, got %', bal;
    END IF;
    SELECT array_agg(transfer_id ORDER BY transfer_id) INTO ids FROM transfer_errors;
    IF ids IS DISTINCT FROM ARRAY[2, 3] THEN
        RAISE EXCEPTION 'FAIL: transfer_errors should list transfers {2,3}, got %', ids;
    END IF;
END $$;
