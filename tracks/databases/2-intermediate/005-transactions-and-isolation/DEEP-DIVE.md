# 005 · Deep dive: Transactions and isolation

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small extension of `exercise/transfers.sql`, or a two-session experiment like the lesson's Part 2. `./check.sh 2-intermediate/005-transactions-and-isolation` must still print `PASS`, and most drills add assertions in a scratch file `drill.sql` that you run right after the check.

How to run a drill (from `tracks/databases`, Postgres 17 as in the track README):

```bash
./check.sh 2-intermediate/005-transactions-and-isolation \
  && docker compose exec -T db psql -U learn -d learn -v ON_ERROR_STOP=1 < drill.sql
```

`check.sh` leaves the `lesson` schema loaded, so start `drill.sql` with `SET search_path TO lesson;`. After the check, balances are `{8000, 4000, 3000}` and `transfer_errors` holds transfers 2 and 3. `check.sql` also leaves its helper `raises(sql text)` behind, which returns true if running `sql` throws, so drills can use it: `IF NOT raises($$SELECT deposit(99, 100)$$) THEN RAISE EXCEPTION 'FAIL: ...'; END IF;`. Keep `drill.sql` out of git.

For two-session drills, open terminals A and B as in the lesson's Part 2.

Contents:
1. [Transactions and savepoints](#1-transactions-and-savepoints)
2. [Isolation levels in PostgreSQL](#2-isolation-levels-in-postgresql)
3. [Lost updates](#3-lost-updates)
4. [Write skew and SERIALIZABLE](#4-write-skew-and-serializable)
5. [Short transactions and retries](#5-short-transactions-and-retries)

---

## 1. Transactions and savepoints

### Autocommit and blocks
Outside `BEGIN ... COMMIT`, every statement is its own transaction. Inside, all statements commit or roll back together. A function call is part of the statement that calls it, so a PL/pgSQL function is atomic: if it raises, everything it did is undone.

### The aborted state
After any error inside a transaction block, Postgres refuses further statements:

```
ERROR:  current transaction is aborted, commands ignored until end of transaction block
```

(SQLSTATE `25P02`.) The only ways out are `ROLLBACK` or `ROLLBACK TO SAVEPOINT`. Application code that catches an error and carries on with the same connection hits this; so do connection pools that hand out a connection left in this state.

### Savepoints
```sql
BEGIN;
UPDATE accounts SET balance_cents = balance_cents - 100 WHERE id = 1;
SAVEPOINT before_risky;
UPDATE accounts SET balance_cents = balance_cents + 100 WHERE id = 99;  -- suppose it errors
ROLLBACK TO SAVEPOINT before_risky;   -- undo only the part after the savepoint; the block is usable again
RELEASE SAVEPOINT before_risky;       -- optional: forget the savepoint, keep the work
COMMIT;
```

In PL/pgSQL, `BEGIN ... EXCEPTION ... END` sets a savepoint on entry. If the exception handler runs, everything since the savepoint is rolled back, **including** writes made by functions called inside the block, but local PL/pgSQL variables keep their values. That's why `apply_pending_transfers` can count successes in a variable.

### Costs of savepoints
- The docs warn that a block with an `EXCEPTION` clause is significantly more expensive to enter and exit than one without. Don't wrap every statement "just in case".
- Each savepoint that writes gets a subtransaction ID. A transaction with more than 64 of them overflows a per-backend cache, which can slow down other sessions (and replicas) that need to check row visibility. A batch of 10,000 transfers in one transaction, each in its own exception block, is exactly that pattern. Split huge batches into several transactions.

### Functions can't commit; procedures can
A function always runs inside its caller's transaction. Since Postgres 11, a `PROCEDURE` invoked with `CALL` (not inside an explicit transaction block) may `COMMIT` and `ROLLBACK` part-way, which suits long batch jobs. Not inside a block with an `EXCEPTION` clause, though.

### Choose error codes on purpose
`RAISE EXCEPTION '...'` uses SQLSTATE `P0001` (`raise_exception`). Give errors meaningful codes so callers can branch without parsing text:

```sql
RAISE EXCEPTION 'account % does not exist', p_to USING ERRCODE = 'no_data_found';  -- P0002
```

In a handler, `SQLSTATE` and `SQLERRM` hold the code and message.

**Drill:** make the batch log *why* each transfer failed. In `exercise/transfers.sql`, add `ALTER TABLE transfer_errors ADD COLUMN sqlstate text;`, raise insufficient funds with `ERRCODE = 'check_violation'` and a missing account with `ERRCODE = 'no_data_found'` (you'll need a separate existence check to tell "no such source" from "not enough money"), and record `SQLSTATE` in the handler. In `drill.sql`, assert that `array_agg(sqlstate ORDER BY transfer_id)` from `transfer_errors` is `{23514,P0002}`.

---

## 2. Isolation levels in PostgreSQL

### What Postgres actually implements

| Requested | You get | Snapshot taken |
|---|---|---|
| `READ UNCOMMITTED` | `READ COMMITTED` (Postgres never shows uncommitted data) | per statement |
| `READ COMMITTED` (default) | read committed | at the start of **each statement** |
| `REPEATABLE READ` | snapshot isolation | at the **first statement** of the transaction (not at `BEGIN`) |
| `SERIALIZABLE` | Serializable Snapshot Isolation (SSI, since 9.1) | as `REPEATABLE READ`, plus dependency tracking |

### Anomalies, Postgres version

| Anomaly | READ COMMITTED | REPEATABLE READ | SERIALIZABLE |
|---|---|---|---|
| dirty read | no | no | no |
| non-repeatable read | **yes** | no | no |
| phantom read | **yes** | no (stronger than the SQL standard requires) | no |
| lost update (read-modify-write in app) | **yes** | no: error `40001` | no: error `40001` |
| write skew | **yes** | **yes** | no: error `40001` |

### How an `UPDATE` behaves under each level
Both levels find rows using their snapshot. The difference is what happens when the target row was changed by a transaction that committed after the snapshot:
- **READ COMMITTED:** wait for that transaction if it is still running; once it commits, re-check the `WHERE` clause against the **new** row version and update that (or skip it if it no longer matches). Only the conflicting row is re-checked; the rest of the query is not re-run, which can give surprising results for complex statements.
- **REPEATABLE READ / SERIALIZABLE:** wait if necessary, then fail with `could not serialize access due to concurrent update` (`40001`). The transaction must be retried from the start.

### Setting the level
```sql
BEGIN ISOLATION LEVEL REPEATABLE READ;   -- or: BEGIN; SET TRANSACTION ISOLATION LEVEL ...; (before any query)
SHOW transaction_isolation;
SET default_transaction_isolation = 'serializable';   -- for the session; can also be set per role or database
```

`SET TRANSACTION` must come before the first query in the transaction; after that it's an error.

### Snapshots and reads
Plain `SELECT` never takes row locks and never waits for writers, at any level. MVCC (lesson 011) keeps old row versions around so each snapshot can see the data as of its start time. The price: long-running snapshots keep old versions from being vacuumed.

**Drill (two sessions):** prove that the snapshot is taken at the first query, not at `BEGIN`. In A: `BEGIN ISOLATION LEVEL REPEATABLE READ;` (no query yet). In B: `UPDATE accounts SET balance_cents = balance_cents + 1 WHERE id = 3;`. In A: `SELECT balance_cents FROM accounts WHERE id = 3;` shows B's change. Run B's update again, then A's `SELECT` again: the value doesn't move now. `COMMIT` A and check it moves. Then repeat with `READ COMMITTED` and predict every result before you run it.

---

## 3. Lost updates

### The shape of the bug
```
A: SELECT balance → 5000            B: SELECT balance → 5000
A: UPDATE SET balance = 5100        B: UPDATE SET balance = 5200   (waits for A's row lock)
A: COMMIT                           B: update proceeds, writes 5200. A's +100 is gone.
```
Nothing failed and nothing was logged. It is the most common concurrency bug in web apps, and ORMs that load an object, change a field and `save()` it produce it by default.

### Fixes compared

| Fix | How | Trade-off |
|---|---|---|
| Atomic update | `SET balance = balance + $1`, conditions in `WHERE` | best when the new value is computable in SQL |
| `RETURNING` | `UPDATE ... RETURNING balance_cents` | get the new value without a second read (or a race) |
| Pessimistic lock | `SELECT ... FOR UPDATE`, then compute, then `UPDATE` | needed when app logic sits between read and write; holds a lock meanwhile (lesson 006) |
| Optimistic check | `UPDATE ... WHERE id = $1 AND version = $2` | no lock held; caller handles "0 rows" (lesson 006) |
| Higher isolation | `REPEATABLE READ` + retry on `40001` | catches it everywhere, but every caller needs retry logic |

### Upserts
Insert-or-increment has the same race if written as "SELECT, then INSERT or UPDATE". `ON CONFLICT` does it atomically:

```sql
INSERT INTO daily_counts (day, n) VALUES (current_date, 1)
ON CONFLICT (day) DO UPDATE SET n = daily_counts.n + EXCLUDED.n;
```

### Gotcha: conditional updates and `FOUND`
`UPDATE ... WHERE id = $1 AND balance_cents >= $2` folds "check" and "change" into one statement. When it updates zero rows you don't know *why* (no such account, or not enough money) without a follow-up read. That read is fine for error messages: the decision has already been made atomically.

**Drill:** add `deposit(p_id bigint, p_amount bigint) RETURNS bigint` that adds `p_amount` with a single `UPDATE ... RETURNING balance_cents INTO ...` and returns the new balance, raising for a non-positive amount or a missing account. In `drill.sql`, assert `deposit(3, 100)` returns `3100`, and that `deposit(99, 100)` and `deposit(1, 0)` raise (use `raises`). Then rerun the lesson's lost-update experiment, with both sessions calling `deposit(3, 100)` in open transactions, and confirm nothing is lost.

---

## 4. Write skew and SERIALIZABLE

### Why snapshot isolation misses it
In the doctors example, A and B each read both rows and each update a **different** row. No row is written twice, so there is no write-write conflict to detect. Each transaction was correct against its snapshot; together they broke the rule. Other examples: two users grabbing the last username via "check, then insert"; double-spending from two accounts that must jointly stay positive; booking the last seat counted from a `count(*)`.

### How SSI catches it
Under `SERIALIZABLE`, reads take **SIRead** (predicate) locks. They block nothing; they record what each transaction read. When transaction B writes something A read, Postgres records a read-write dependency. A cycle-like pattern of these dependencies (a "dangerous structure") means no serial order could produce the result, and one transaction gets `40001 could not serialize access due to read/write dependencies among transactions`.

Practical consequences:
- **False positives happen.** SSI can abort transactions that would actually have been fine. Retrying is normal operation, not an incident.
- **Every transaction involved must be SERIALIZABLE.** A `READ COMMITTED` writer bypasses the protection.
- **Indexes reduce false positives.** A sequential scan takes a predicate lock on the whole table; an index scan locks only the index ranges it read. Lock granularity also escalates from rows to pages to the whole relation when there are many (`max_pred_locks_per_transaction`, default 64).
- **Declare read-only transactions:** `BEGIN ISOLATION LEVEL SERIALIZABLE READ ONLY` helps SSI, and `... READ ONLY DEFERRABLE` waits for a safe snapshot and then can never fail with `40001` (good for long reports).
- `pg_locks` shows them with `mode = 'SIReadLock'`.

### Without SERIALIZABLE: materialise the conflict
Make the transactions write to (or lock) the same row, so ordinary row locks serialise them:
- lock the rows you base the decision on: `SELECT ... FOR UPDATE`;
- or lock one parent row that represents the rule (the shift, the account group) with `FOR UPDATE`;
- or make it a constraint, when the rule fits one (lesson 004).

Note `FOR UPDATE` isn't allowed with aggregates: `SELECT count(*) ... FOR UPDATE` is an error. Lock first, then count in a separate statement, which under `READ COMMITTED` takes a fresh snapshot after the lock is granted.

**Drill:** write `go_off_duty(p_doctor text) RETURNS void` that is safe under plain `READ COMMITTED`: lock every on-duty row (`PERFORM 1 FROM on_call WHERE on_duty FOR UPDATE;`), then count the on-duty doctors other than `p_doctor`, raise if there are none, otherwise update. In `drill.sql`: `UPDATE on_call SET on_duty = true;`, then `SELECT go_off_duty('alice');`, then assert `raises($$SELECT go_off_duty('bob')$$)`. Finally repeat the lesson's two-terminal write-skew experiment with `BEGIN;` (READ COMMITTED) and `SELECT go_off_duty(...)` in each: B waits for A, then refuses.

---

## 5. Short transactions and retries

### Why long transactions hurt
An open transaction, even one sitting idle:
- holds every lock it took, so other writers queue (and DDL queues behind them, lesson 006);
- holds back the **xmin horizon**, so `VACUUM` can't remove row versions that died after its snapshot, and tables and indexes bloat;
- in `idle in transaction` state, often means an app bug: a code path that forgot to commit, or a request that awaits an HTTP call while holding the transaction.

### Timeouts that protect you

| Setting | Ends | Since |
|---|---|---|
| `statement_timeout` | a single statement running too long | long ago |
| `lock_timeout` | waiting for a lock too long | 9.3 |
| `idle_in_transaction_session_timeout` | the **session**, if idle inside a transaction too long | 9.6 |
| `transaction_timeout` | the **session**, if a transaction lasts too long in total | **17** |

Set them per role or database (`ALTER ROLE app SET statement_timeout = '5s';`) so every connection gets them. A terminated session shows up in the app as a lost connection; pools must cope.

### Retry the whole transaction
On `40001` (serialization failure) or `40P01` (deadlock), the transaction is already rolled back. Retry **from the first statement**, re-reading data, because the decision you made may no longer hold. Never retry just the failing statement. In Python with psycopg 3, for example:

```python
import random
import time

from psycopg import errors

RETRYABLE = (errors.SerializationFailure, errors.DeadlockDetected)


def run_serializable(conn, work, attempts=5):
    """conn must be in autocommit mode, so conn.transaction() issues BEGIN/COMMIT."""
    for attempt in range(attempts):
        try:
            with conn.transaction():
                conn.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE")
                return work(conn)
        except RETRYABLE:
            if attempt == attempts - 1:
                raise
            time.sleep(random.uniform(0, 0.01 * 2 ** attempt))  # jittered backoff
```

Rules for `work`: no side effects outside the database (emails, HTTP calls) because it may run several times, and no reliance on values read in an earlier attempt. If the commit itself fails with a network error, you don't know whether it committed; idempotency keys (backend lesson 009) handle that.

### Choosing a level
- Default to `READ COMMITTED` with atomic statements and explicit locks where needed. It is what Postgres is tuned for and what most code assumes.
- Use `SERIALIZABLE` for code with complex invariants that are hard to lock correctly, and accept the retries.
- Use `REPEATABLE READ` (or `SERIALIZABLE READ ONLY DEFERRABLE`) for reports that need one consistent view across several queries.

**Drill (two sessions):** in A, run `SET transaction_timeout = '5s'; BEGIN; SELECT * FROM accounts;` and wait. After 5 seconds, run any query in A: the session was terminated and psql reconnects. Then in A, `SET idle_in_transaction_session_timeout = '3s'; BEGIN; UPDATE accounts SET balance_cents = balance_cents WHERE id = 1;` and, before 3 seconds pass, in B try `UPDATE accounts SET balance_cents = balance_cents + 1 WHERE id = 1;`. B waits, then proceeds as soon as A's session is killed and its transaction rolled back. Finish with `./check.sh` to confirm `PASS`.

---

## Further reading
- [PostgreSQL: Transaction isolation](https://www.postgresql.org/docs/current/transaction-iso.html)
- [PostgreSQL: Serialization failure handling](https://www.postgresql.org/docs/current/mvcc-serialization-failure-handling.html)
- [PostgreSQL: PL/pgSQL trapping errors](https://www.postgresql.org/docs/current/plpgsql-control-structures.html#PLPGSQL-ERROR-TRAPPING)
- [PostgreSQL: SAVEPOINT](https://www.postgresql.org/docs/current/sql-savepoint.html)
- [PostgreSQL: Client connection defaults (timeouts)](https://www.postgresql.org/docs/current/runtime-config-client.html)
- [PostgreSQL wiki: SSI (examples of what SERIALIZABLE catches)](https://wiki.postgresql.org/wiki/SSI)
- [Martin Kleppmann, *Designing Data-Intensive Applications*, ch. 7 "Transactions"](https://dataintensive.net/)

Back to [the lesson](README.md).
