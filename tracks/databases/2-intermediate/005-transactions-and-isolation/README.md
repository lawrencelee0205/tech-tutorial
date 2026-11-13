# 005 · Transactions and isolation

> Track: `databases` · Level: intermediate · Time: ~30 min

## Why it matters (2 min)
Concurrency bugs don't show up in tests or on your laptop. They show up as a balance that is off by one deposit, once a week, under load. Code that reads a value, computes in the app, and writes it back looks fine in review and still loses updates. Deciding what has to be atomic, and which isolation level and retry strategy a piece of code needs, means reasoning about interleavings, and tools don't do that reliably for you.

## Core concepts (8–10 min)

**A transaction is all or nothing.** Every statement is a transaction on its own; `BEGIN ... COMMIT` groups several. An error aborts the whole transaction unless you set a **savepoint** and roll back to it. In PL/pgSQL, a `BEGIN ... EXCEPTION ... END` block *is* a savepoint.

**Isolation levels** decide what a transaction sees of others running at the same time:

| Level | Snapshot | Still possible |
|---|---|---|
| `READ COMMITTED` (default) | new snapshot for **each statement** | lost updates (read-modify-write in the app), write skew |
| `REPEATABLE READ` | one snapshot for the **whole transaction** | write skew; concurrent update of the same row → error `40001` |
| `SERIALIZABLE` | like REPEATABLE READ, plus conflict detection | nothing: any anomaly → error `40001`, you retry |

Postgres never shows you uncommitted data (no "dirty reads") at any level.

**Lost update.** Two transactions read `balance = 5000`, each adds its deposit in app code, each writes its own result. One deposit vanishes. Fixes, from simplest:
1. Let the database do the math in one statement: `UPDATE ... SET balance = balance + 100`. Under READ COMMITTED a concurrent `UPDATE` of the same row waits, then re-evaluates against the new value.
2. Lock the row when reading it: `SELECT ... FOR UPDATE` (lesson 006).
3. `REPEATABLE READ`/`SERIALIZABLE` + **retry** the whole transaction on SQLSTATE `40001`.

**Write skew.** Two transactions read the same rows, each writes a *different* row, and together they break a rule neither broke alone (two doctors both go off call). Only `SERIALIZABLE` (or explicit locks) catches it.

**Rule of thumb:** keep transactions short, never wait on the network or a user inside one, and if you use REPEATABLE READ or SERIALIZABLE, put retries in your code from day one.

## Hands-on (10–15 min)

**Part 1, auto-checked.** In `exercise/transfers.sql` write:

- `transfer(p_from bigint, p_to bigint, p_amount bigint) RETURNS void`: moves money all-or-nothing; raises an error for a non-positive amount, insufficient funds, or a missing account
- `apply_pending_transfers() RETURNS integer`: applies every row of `pending_transfers` in `id` order, logs failures to `transfer_errors(transfer_id, message)` without stopping, returns the number that succeeded

```bash
cd tracks/databases
./check.sh 2-intermediate/005-transactions-and-isolation
```

Done = `PASS`.

**Part 2, see it with two sessions (10 min).** The check runs in one session, so it can't show concurrency. Open two terminals, A and B, in `tracks/databases`, and in each run:

```bash
docker compose exec db psql -U learn -d learn
```
```sql
SET search_path TO lesson;   -- the tables exist after any run of check.sh
```

*Lost update* (READ COMMITTED). The app reads the balance, adds a deposit, writes the result:

| Step | Terminal A | Terminal B |
|---|---|---|
| 1 | `BEGIN;` `SELECT balance_cents FROM accounts WHERE id = 3;` | |
| 2 | | `BEGIN;` `SELECT balance_cents FROM accounts WHERE id = 3;` |
| 3 | `UPDATE accounts SET balance_cents = <value you read> + 100 WHERE id = 3;` `COMMIT;` | |
| 4 | | `UPDATE accounts SET balance_cents = <value you read> + 200 WHERE id = 3;` `COMMIT;` |

`SELECT balance_cents FROM accounts WHERE id = 3;` shows that A's 100 is gone. Repeat with `SET balance_cents = balance_cents + 100` and nothing is lost. Repeat once more with `BEGIN ISOLATION LEVEL REPEATABLE READ;` in both and the original read-then-write: B's update fails with `could not serialize access due to concurrent update`, which your app would catch and retry.

*Write skew* (rule: at least one doctor on duty):

| Step | Terminal A | Terminal B |
|---|---|---|
| 1 | `BEGIN ISOLATION LEVEL REPEATABLE READ;` `SELECT count(*) FROM on_call WHERE on_duty;` → 2 | |
| 2 | | `BEGIN ISOLATION LEVEL REPEATABLE READ;` `SELECT count(*) FROM on_call WHERE on_duty;` → 2 |
| 3 | `UPDATE on_call SET on_duty = false WHERE doctor = 'alice';` | |
| 4 | | `UPDATE on_call SET on_duty = false WHERE doctor = 'bob';` |
| 5 | `COMMIT;` | `COMMIT;` |

Both commit and nobody is on duty. Reset with `UPDATE on_call SET on_duty = true;` and repeat with `SERIALIZABLE`: the second `COMMIT` fails with `could not serialize access due to read/write dependencies`.

## Check yourself
1. Why is `UPDATE ... SET balance = balance - 100 WHERE id = 1 AND balance >= 100` safe under READ COMMITTED, while `SELECT balance` followed by `UPDATE ... SET balance = 4900` is not?
2. You switch a service to SERIALIZABLE. What code change must ship with it?
3. In `apply_pending_transfers`, what would happen without the inner `BEGIN ... EXCEPTION` block?

<details>
<summary>Answers</summary>

1. The single UPDATE reads and writes the row while holding its row lock. If another transaction changed the row first, Postgres waits and re-checks the `WHERE` against the newest version. The SELECT-then-UPDATE writes a value computed from a snapshot that may already be stale.
2. Retry logic: catch SQLSTATE `40001` (and `40P01`, deadlock) and rerun the *whole* transaction, not just the failed statement, ideally with a small backoff and a retry limit.
3. The first failing transfer would abort the entire function call, so the whole batch, including the transfers that had already succeeded, would be rolled back. With the savepoint, only the failing transfer is undone.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (transactions and savepoints, isolation levels, lost updates, write skew, short transactions and retries), each with a drill
- [PostgreSQL: transaction isolation](https://www.postgresql.org/docs/current/transaction-iso.html)
- [Martin Kleppmann, *Designing Data-Intensive Applications*, ch. 7 "Transactions"](https://dataintensive.net/)

## Next
→ [006 · Locking and deadlocks](../006-locking-and-deadlocks/)
