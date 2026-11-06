-- CONCURRENTLY: reads and writes continue during the build (SHARE UPDATE EXCLUSIVE lock).
-- Costs: slower, can't run inside a transaction block, waits for all older transactions,
-- and on failure leaves an INVALID index you must DROP INDEX CONCURRENTLY and retry.
CREATE UNIQUE INDEX CONCURRENTLY users_email_normalized_idx ON users (email_normalized);
