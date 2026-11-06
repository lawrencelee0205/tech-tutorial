-- Exact function names and signatures matter: check.sql calls them.

-- TODO: transfer(p_from bigint, p_to bigint, p_amount bigint) RETURNS void
--   moves p_amount cents from account p_from to account p_to, all or nothing
--   must RAISE an error (and change nothing) when:
--     p_amount <= 0, the source doesn't have enough money, or either account doesn't exist
--   Hint: don't SELECT the balance and then UPDATE it with a value computed in your code.
--   Let one UPDATE both check and change the balance, then look at FOUND.

-- TODO: apply_pending_transfers() RETURNS integer
--   runs transfer() for every row of pending_transfers, in id order
--   a failing transfer must not stop the batch or leave half-done changes behind:
--   record it in transfer_errors (transfer_id, message = SQLERRM) and carry on
--   returns how many transfers succeeded
--   Hint: in PL/pgSQL, BEGIN ... EXCEPTION WHEN OTHERS THEN ... END is a savepoint.
