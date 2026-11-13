# 006 · Deep dive: Locking and deadlocks

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small extension of `exercise/locking.sql`, or a multi-session experiment like the lesson's Part 2. `./check.sh 2-intermediate/006-locking-and-deadlocks` must still print `PASS`, and most drills add assertions in a scratch file `drill.sql` that you run right after the check.

How to run a drill (from `tracks/databases`, Postgres 17 as in the track README):

```bash
./check.sh 2-intermediate/006-locking-and-deadlocks \
  && docker compose exec -T db psql -U learn -d learn -v ON_ERROR_STOP=1 < drill.sql
```

`check.sh` leaves the `lesson` schema loaded, so start `drill.sql` with `SET search_path TO lesson;`. After the check, jobs 1, 2, 5 and 7 are `running` (claimed by `w1`/`w2`), job 3 is `running` with `locked_by = 'w0'` but **no** `locked_at`, job 4 is queued for the future, job 6 is `done`, and document 1 is at version 2 (`'second draft'`). For multi-session drills, open terminals as in the lesson's Part 2, and reset the jobs first if needed:

```sql
UPDATE jobs SET status = 'queued', locked_by = NULL, locked_at = NULL WHERE id IN (1, 2, 5, 7);
```

Keep `drill.sql` out of git.

Contents:
1. [Row locks](#1-row-locks)
2. [Table locks](#2-table-locks)
3. [Lock queues and seeing who blocks whom](#3-lock-queues-and-seeing-who-blocks-whom)
4. [Deadlocks](#4-deadlocks)
5. [Job queues with SKIP LOCKED](#5-job-queues-with-skip-locked)
6. [Optimistic and advisory locks](#6-optimistic-and-advisory-locks)

---

## 1. Row locks

### Four strengths
Row locks conflict only with other row locks on the **same row**, never with plain reads.

| Requested ↓ / held → | `FOR KEY SHARE` | `FOR SHARE` | `FOR NO KEY UPDATE` | `FOR UPDATE` |
|---|---|---|---|---|
| `FOR KEY SHARE` | | | | conflict |
| `FOR SHARE` | | | conflict | conflict |
| `FOR NO KEY UPDATE` | | conflict | conflict | conflict |
| `FOR UPDATE` | conflict | conflict | conflict | conflict |

Who takes what:
- `DELETE`, and an `UPDATE` that changes a column with a unique index usable by a foreign key: `FOR UPDATE`.
- Any other `UPDATE`: `FOR NO KEY UPDATE`.
- Foreign key checks (inserting a child row checks its parent): `FOR KEY SHARE` on the parent row.

That design is why inserting an `order_items` row doesn't block on someone updating the order's `status`: `FOR KEY SHARE` and `FOR NO KEY UPDATE` don't conflict. An explicit `SELECT ... FOR UPDATE` on the parent, however, *does* block those inserts. Use the weakest lock that protects what you're about to do; `FOR NO KEY UPDATE` is usually enough when you won't delete the row or change its key.

### Where row locks live
Postgres stores row locks in the row itself (the `xmax` field of the tuple header), not in shared memory, so it can lock millions of rows without running out of lock memory. The flip side: `pg_locks` doesn't list every locked row. A session waiting for a row lock shows up as waiting on the *transaction ID* of the holder (`locktype = 'transactionid'`), plus a short-lived `tuple` lock.

### Waiting options
| Clause | If the row is locked |
|---|---|
| (none) | wait until the holder commits or rolls back |
| `NOWAIT` | fail at once with `55P03 lock_not_available` |
| `SKIP LOCKED` | silently leave the row out of the result |

All row locks are held until the transaction ends. There is no "unlock row" statement.

**Drill:** add `job_logs(job_id integer NOT NULL REFERENCES jobs (id), message text NOT NULL)` to `exercise/locking.sql`. Reset the jobs, then in A: `BEGIN; SELECT id FROM claim_jobs('A', 1);` (job 2), and in B: `INSERT INTO job_logs VALUES (2, 'hello');`. With the reference-style `FOR UPDATE SKIP LOCKED`, B waits until A ends. Change `claim_jobs` to `FOR NO KEY UPDATE SKIP LOCKED`, rerun `./check.sh` (still `PASS`), and repeat: B's insert goes through immediately. Then in B try `SELECT * FROM jobs WHERE id = 2 FOR UPDATE NOWAIT;` and read the error.

---

## 2. Table locks

### All eight modes
Every statement takes a table-level lock, held until the transaction ends. Most are mutually compatible; the table shows what each conflicts with.

| Mode | Taken by (examples) | Conflicts with |
|---|---|---|
| `ACCESS SHARE` | `SELECT` | `ACCESS EXCLUSIVE` |
| `ROW SHARE` | `SELECT ... FOR UPDATE/SHARE` | `EXCLUSIVE`, `ACCESS EXCLUSIVE` |
| `ROW EXCLUSIVE` | `INSERT`, `UPDATE`, `DELETE`, `MERGE` | `SHARE` and everything stronger |
| `SHARE UPDATE EXCLUSIVE` | `VACUUM`, `ANALYZE`, `CREATE INDEX CONCURRENTLY`, `ALTER TABLE ... VALIDATE CONSTRAINT` | itself and everything stronger |
| `SHARE` | `CREATE INDEX` (not concurrent) | `ROW EXCLUSIVE`, `SHARE UPDATE EXCLUSIVE` and everything stronger except itself |
| `SHARE ROW EXCLUSIVE` | `CREATE TRIGGER`, `ALTER TABLE ... ADD FOREIGN KEY` | `ROW EXCLUSIVE` and everything stronger |
| `EXCLUSIVE` | `REFRESH MATERIALIZED VIEW CONCURRENTLY` | everything except `ACCESS SHARE` |
| `ACCESS EXCLUSIVE` | `DROP`, `TRUNCATE`, `VACUUM FULL`, `CLUSTER`, most `ALTER TABLE`, `LOCK TABLE` | everything, including `SELECT` |

Reading the table: `SHARE` conflicts with `ROW EXCLUSIVE`, so a plain `CREATE INDEX` blocks all writes for the whole build, but still allows reads. Two plain `CREATE INDEX` on one table can run together (`SHARE` doesn't conflict with itself); two `VACUUM`s can't.

### ALTER TABLE is not one thing
Some subcommands take weaker locks than `ACCESS EXCLUSIVE`. For example `ADD FOREIGN KEY` takes `SHARE ROW EXCLUSIVE`, and `VALIDATE CONSTRAINT` takes `SHARE UPDATE EXCLUSIVE`. And even an `ACCESS EXCLUSIVE` change can be instant if it needs no table rewrite, like `ADD COLUMN` with no default or a constant default (Postgres 11+). Instant isn't harmless, though: the lock still has to be *acquired*, which is section 3's problem.

### Explicit table locks
`LOCK TABLE jobs IN SHARE ROW EXCLUSIVE MODE;` exists for rare cases (preventing concurrent writes during a consistency check). `LOCK TABLE` with no mode means `ACCESS EXCLUSIVE`. Reach for row locks or advisory locks first.

**Drill:** in `drill.sql`, prove which table locks your own transaction holds:

```sql
BEGIN;
SELECT 1 FROM jobs WHERE id = 1 FOR UPDATE;
UPDATE jobs SET attempts = attempts WHERE id = 1;
DO $$
DECLARE modes text[];
BEGIN
    SELECT array_agg(mode ORDER BY mode) INTO modes
    FROM pg_locks WHERE pid = pg_backend_pid() AND relation = 'jobs'::regclass;
    IF NOT modes @> ARRAY['RowShareLock', 'RowExclusiveLock'] THEN
        RAISE EXCEPTION 'FAIL: expected RowShareLock and RowExclusiveLock on jobs, got %', modes;
    END IF;
END $$;
ROLLBACK;
```

Then add `CREATE INDEX ON jobs (kind);` before the `DO` block and extend the assertion to expect `ShareLock` as well.

---

## 3. Lock queues and seeing who blocks whom

### Why a fast ALTER causes an outage
Lock requests on a table queue in order. A new request that conflicts with anything **already waiting** waits too, even if it is compatible with what is currently held. So:

1. A long transaction holds `ACCESS SHARE` on `jobs` (it ran a `SELECT` and hasn't committed).
2. A migration runs `ALTER TABLE jobs ADD COLUMN note text`. It needs `ACCESS EXCLUSIVE`, conflicts with step 1, and waits.
3. Every new `SELECT` on `jobs` conflicts with the waiting `ACCESS EXCLUSIVE` and queues behind it.

The `ALTER` would take a millisecond, but the table is unreadable for as long as the transaction in step 1 lives.

### The fix: fail fast, retry
```sql
SET lock_timeout = '3s';
ALTER TABLE jobs ADD COLUMN note text;   -- gives up after 3 s instead of blocking everyone
```
If it times out (`55P03`, `canceling statement due to lock timeout`), the queue drains and you retry later, ideally in a loop with backoff in your migration tool. Also hunt the root cause: long or idle-in-transaction sessions.

### Seeing it
`pg_blocking_pids(pid)` returns who blocks a session, whether the reason is a lock they hold or a queue position ahead of it:

```sql
SELECT a.pid,
       pg_blocking_pids(a.pid)            AS blocked_by,
       a.state,
       a.wait_event_type, a.wait_event,
       now() - a.xact_start               AS xact_age,
       left(a.query, 60)                  AS query
FROM pg_stat_activity a
WHERE a.datname = current_database() AND a.pid <> pg_backend_pid()
ORDER BY a.xact_start;
```

`wait_event_type = 'Lock'` with `wait_event = 'relation'` is a table lock wait; `'transactionid'` or `'tuple'` is a row lock wait. The session at the root of the tree (blocking others, blocked by nobody) is the one to look at. If you must, `SELECT pg_cancel_backend(pid)` cancels its current query and `pg_terminate_backend(pid)` ends its session (its transaction rolls back).

### Long transactions are the usual suspect
`state = 'idle in transaction'` with a large `xact_age` is the classic culprit: an app that opened a transaction and is busy elsewhere. `idle_in_transaction_session_timeout` (lesson 005) stops these from living forever.

**Drill (three sessions):** in A: `BEGIN; SELECT count(*) FROM jobs;` and leave it open. In B: `ALTER TABLE jobs ADD COLUMN note text;` (it waits). In C: `SELECT count(*) FROM jobs;` (it waits too, behind B). In a fourth session run the query above and identify A as the root. `ROLLBACK` A, let B and C finish, then `ALTER TABLE jobs DROP COLUMN note;`. Now repeat with `SET lock_timeout = '2s';` in B first: B fails after 2 seconds and C never gets stuck.

---

## 4. Deadlocks

### Detection
A waiting session sleeps for `deadlock_timeout` (default 1 s), then checks for a cycle in the waits-for graph. If it finds one, one transaction in the cycle is aborted with `40P01 deadlock detected`, and the error's detail names the processes and what they were waiting for. Which transaction gets aborted is hard to predict, so both sides need retry handling. Checking only after a delay keeps the expensive check off the fast path; most lock waits end on their own.

### Prevention: one global lock order
Deadlocks need two transactions that take the same locks in different orders. Fix the order:

```sql
-- lock both rows, lowest id first, before changing either
SELECT id FROM accounts WHERE id IN ($1, $2) ORDER BY id FOR UPDATE;
```

With `ORDER BY` and `FOR UPDATE`, rows are locked in the sorted order. A plain multi-row `UPDATE ... WHERE id IN (...)` locks rows in whatever order the scan visits them, and `UPDATE` has no `ORDER BY`, so two such updates over overlapping row sets can deadlock. Lock first with an ordered `SELECT ... FOR UPDATE`, then update.

### Less obvious sources
- **Foreign keys:** two transactions inserting children of each other's locked parents.
- **Unique indexes:** two transactions inserting the same keys in opposite orders wait on each other's uncommitted inserts.
- **Mixed lock strengths:** two sessions holding `FOR SHARE` on a row that both then try to `UPDATE`.
- **Lock upgrades on tables:** two transactions holding `ACCESS SHARE` that both try `LOCK TABLE ... EXCLUSIVE`.

### Diagnosing
Set `log_lock_waits = on` to log any lock wait longer than `deadlock_timeout`; deadlock errors are logged with both queries. Short transactions make deadlocks rarer simply because there is less time for interleaving.

**Drill:** add `swap_priority(p_a integer, p_b integer) RETURNS void` that first locks both jobs in id order with `PERFORM 1 FROM jobs WHERE id IN (p_a, p_b) ORDER BY id FOR UPDATE;`, then swaps their `priority` values. In `drill.sql`, call `swap_priority(2, 1)` and assert job 1 now has priority 10 and job 2 has 0. Then reproduce the lesson's two-terminal deadlock with raw `UPDATE`s, and replay it with `BEGIN; SELECT swap_priority(1, 2);` in A and `BEGIN; SELECT swap_priority(2, 1);` in B: B simply waits for A, no deadlock.

---

## 5. Job queues with SKIP LOCKED

### What `SKIP LOCKED` promises, and what it doesn't
Each worker locks a few due rows and skips rows other workers have locked, so workers never block each other and never claim the same job. The result is deliberately **not** a consistent view: a skipped row may be about to be released by a rollback. That's fine for queues and wrong for almost anything else (reports, balances).

### The claim pattern
The lesson's version runs the pick and the update in one statement. The same thing with a CTE, which some find easier to read:

```sql
WITH picked AS (
    SELECT id FROM jobs
    WHERE status = 'queued' AND run_at <= now()
    ORDER BY priority DESC, run_at
    LIMIT 10
    FOR UPDATE SKIP LOCKED
)
UPDATE jobs j
SET status = 'running', locked_by = 'w1', locked_at = now(), attempts = j.attempts + 1
FROM picked
WHERE j.id = picked.id
RETURNING j.*;
```

The partial index in `setup.sql`, `(priority DESC, run_at) WHERE status = 'queued'`, matches the `WHERE` and the `ORDER BY`, so the pick reads a few index entries instead of scanning finished jobs.

### Two designs for crash safety

| | Claim and commit (the lesson) | Hold the lock while working |
|---|---|---|
| How | mark `running`, commit, do the work, mark `done` | `BEGIN`, lock with `SKIP LOCKED`, do the work, mark `done`, `COMMIT` |
| Worker crash | job stays `running`: needs a reaper | transaction rolls back: job is queued again automatically |
| Long jobs | fine | a transaction open for the whole job (vacuum horizon, connection held) |
| Visibility | you can see who runs what | other sessions see `queued` until commit |

Either way a job can run more than once (a crash after the side effect but before `done`), so handlers must be idempotent.

### Operational gotchas
- **Bloat:** every claim and completion is an `UPDATE`, creating dead row versions. A busy queue table needs aggressive autovacuum settings, or deleting finished jobs (or moving them to an archive table, or partitioning by time and dropping old partitions).
- **Poison jobs:** cap `attempts` and move repeat failures to `failed`, or one bad job is retried forever.
- **Polling:** workers that poll every 100 ms waste queries. `LISTEN`/`NOTIFY` can wake them when jobs arrive, with polling as a fallback.

**Drill:** add `reap_stale_jobs(p_older_than interval) RETURNS integer`: for every `running` job whose `locked_at` is older than `now() - p_older_than` **or NULL** (`coalesce(locked_at, '-infinity')` helps), set it back to `queued` and clear `locked_by` and `locked_at`, or set it to `failed` if `attempts >= 3`; return how many rows it changed. In `drill.sql`, assert `reap_stale_jobs(interval '1 hour')` returns 1 (only job 3, whose `locked_at` is NULL) and that job 3 is now `queued` with `locked_by IS NULL`.

---

## 6. Optimistic and advisory locks

### Optimistic locking across HTTP
A user loads a document, edits for ten minutes, and saves. A database transaction can't (and shouldn't) span those ten minutes, so the version travels with the client:

1. `GET /documents/1` returns the body and `ETag: "2"` (the version).
2. `PUT /documents/1` with `If-Match: "2"` runs `UPDATE ... WHERE id = 1 AND version = 2`.
3. Zero rows updated: reply `412 Precondition Failed` (or `409`), and the client reloads and merges.

Returning the **new** version from the save saves a round trip: `UPDATE ... SET version = version + 1 ... RETURNING version`.

Some ORMs use the system column `xmin` (the ID of the transaction that wrote the row version) as a free version number. It works, but it is a 32-bit internal value that also changes on updates you might not consider "edits". An explicit `version integer` (or an `updated_at` with enough precision) is clearer.

### Advisory locks
An advisory lock is a lock on a number that means whatever your app decides. Postgres enforces it only among callers of the advisory lock functions.

| Function | Scope | Waits? |
|---|---|---|
| `pg_advisory_xact_lock(key)` | until the transaction ends | yes |
| `pg_try_advisory_xact_lock(key)` | until the transaction ends | no: returns `false` |
| `pg_advisory_lock(key)` / `pg_advisory_unlock(key)` | session, until unlocked or disconnected | yes |
| `pg_try_advisory_lock(key)` | session | no |

Keys are one `bigint` or two `integer`s (for example a namespace and an id). Good uses: one instance of a cron job at a time, serialising work per customer without a row to lock, a migration lock.

Gotchas:
- **Prefer the `_xact_` variants.** Session locks survive a rolled-back transaction and must be unlocked explicitly. Lock twice, and you need two unlocks.
- **Connection poolers in transaction mode** (PgBouncer's `pool_mode = transaction`) hand your next transaction to another server session, so session-level locks end up held by a connection you no longer control. Transaction-level locks are safe.
- They live in shared memory like table locks and show up in `pg_locks` with `locktype = 'advisory'`.

**Drill:** add `save_document_v2(p_id integer, p_expected_version integer, p_body text) RETURNS integer` that returns the new version, or NULL on a conflict, using `UPDATE ... RETURNING version INTO ...`. In `drill.sql`, assert that `save_document_v2(1, 2, 'third draft')` returns 3 and that a second call with expected version 2 returns NULL. Then, in two sessions, run `BEGIN; SELECT pg_try_advisory_xact_lock(42);` in A (true) and `SELECT pg_try_advisory_xact_lock(42);` in B (false); `COMMIT` A and B's next try returns true.

---

## Further reading
- [PostgreSQL: Explicit locking (table and row lock modes, deadlocks, advisory locks)](https://www.postgresql.org/docs/current/explicit-locking.html)
- [PostgreSQL: SELECT, the locking clause](https://www.postgresql.org/docs/current/sql-select.html#SQL-FOR-UPDATE-SHARE)
- [PostgreSQL: `pg_locks`](https://www.postgresql.org/docs/current/view-pg-locks.html)
- [PostgreSQL: Monitoring, `pg_stat_activity` and wait events](https://www.postgresql.org/docs/current/monitoring-stats.html)
- [PostgreSQL: Advisory lock functions](https://www.postgresql.org/docs/current/functions-admin.html#FUNCTIONS-ADVISORY-LOCKS)
- [PostgreSQL: Lock management settings (`deadlock_timeout`)](https://www.postgresql.org/docs/current/runtime-config-locks.html)
- [PostgreSQL: ALTER TABLE (lock level of each subcommand)](https://www.postgresql.org/docs/current/sql-altertable.html)

Back to [the lesson](README.md).
