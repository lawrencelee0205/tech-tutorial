# 006 · Locking and deadlocks

> Track: `databases` · Level: intermediate · Time: ~30 min

## Why it matters (2 min)
Locks are how Postgres keeps concurrent writers correct, and also why a "quick" migration or a forgotten open transaction can freeze production. Knowing which statement takes which lock, how to see who blocks whom, and how to design so workers don't fight (job queues, optimistic locking, consistent lock order) is a core on-call skill. AI tools can suggest `FOR UPDATE`, but whether it belongs in your code is a judgment call.

## Core concepts (8–10 min)

**Row locks** are taken by `UPDATE`/`DELETE` and by `SELECT ... FOR UPDATE` (or the weaker `FOR NO KEY UPDATE`, `FOR SHARE`, `FOR KEY SHARE`). They block other *writers* of the same row until the transaction ends. Plain `SELECT`s never block on row locks: MVCC gives them a snapshot (lesson 011).

**Table locks** are taken by every statement. Most are compatible with each other; the one to fear is `ACCESS EXCLUSIVE` (most `ALTER TABLE`, `DROP`, `TRUNCATE`, `VACUUM FULL`), which blocks even reads.

| Statement | Table lock | Blocks |
|---|---|---|
| `SELECT` | `ACCESS SHARE` | only `ACCESS EXCLUSIVE` |
| `INSERT/UPDATE/DELETE` | `ROW EXCLUSIVE` | `SHARE` and stronger (e.g. plain `CREATE INDEX`) |
| `CREATE INDEX CONCURRENTLY`, `VACUUM` | `SHARE UPDATE EXCLUSIVE` | other schema changes, not reads/writes |
| most `ALTER TABLE` | `ACCESS EXCLUSIVE` | everything, including `SELECT` |

**Lock queues.** A waiting `ALTER TABLE` sits in the queue, and every later `SELECT` queues *behind it*. One long-running transaction + one `ALTER` = an outage. Always `SET lock_timeout = '3s'` before DDL (lesson 007).

**Deadlock.** A locks row 1 and wants row 2; B locks row 2 and wants row 1. After `deadlock_timeout` (1s) Postgres kills one of them with `40P01`. Prevent it by **locking in a consistent order** (e.g. always lower id first) and keeping transactions short; handle it by retrying.

**Patterns that avoid fights:**
- **Job queue**: `SELECT ... FOR UPDATE SKIP LOCKED LIMIT n`. Each worker skips rows another worker has locked, so there is no waiting and no double processing.
- **Optimistic locking**: no lock while a user edits; a `version` column, and `UPDATE ... WHERE id = $1 AND version = $2`. Zero rows updated = conflict, tell the user. Good for long "think time" edits, bad for hot rows that conflict constantly.
- **Advisory locks**: `pg_try_advisory_xact_lock(42)` locks an arbitrary number, not a row. Good for "only one instance of this cron job at a time".

**Seeing locks:**
```sql
SELECT pid, state, wait_event_type, wait_event, pg_blocking_pids(pid) AS blocked_by, query
FROM pg_stat_activity WHERE datname = current_database();
```

## Hands-on (10–15 min)

**Part 1, auto-checked.** In `exercise/locking.sql` write:

- `claim_jobs(p_worker text, p_limit integer) RETURNS SETOF jobs`: claims up to `p_limit` due (`status = 'queued' AND run_at <= now()`) jobs, highest `priority` first, then oldest `run_at`; sets `status = 'running'`, `locked_by`, `locked_at`, `attempts + 1`; must use `FOR UPDATE SKIP LOCKED`
- `save_document(p_id integer, p_expected_version integer, p_body text) RETURNS boolean`: optimistic save on `documents(id, body, version)`

```bash
cd tracks/databases
./check.sh 2-intermediate/006-locking-and-deadlocks
```

Done = `PASS`.

**Part 2, two sessions (10 min).** Open terminals A and B in `tracks/databases`, each with `docker compose exec db psql -U learn -d learn` and `SET search_path TO lesson;`. If the check already claimed every job, reset them first:

```sql
UPDATE jobs SET status = 'queued', locked_by = NULL, locked_at = NULL WHERE id IN (1, 2, 5, 7);
```

*Deadlock:*

| Step | Terminal A | Terminal B |
|---|---|---|
| 1 | `BEGIN;` `UPDATE jobs SET attempts = attempts WHERE id = 1;` | |
| 2 | | `BEGIN;` `UPDATE jobs SET attempts = attempts WHERE id = 2;` |
| 3 | `UPDATE jobs SET attempts = attempts WHERE id = 2;` (waits) | |
| 4 | | `UPDATE jobs SET attempts = attempts WHERE id = 1;` |

After about a second one of them gets `ERROR: deadlock detected`. `ROLLBACK;` both. Before step 4, run the `pg_stat_activity` query above in a third terminal to watch A waiting on B.

*SKIP LOCKED:*

| Step | Terminal A | Terminal B |
|---|---|---|
| 1 | `BEGIN;` `SELECT id FROM claim_jobs('A', 1);` (gets job 2) | |
| 2 | | `SELECT id FROM claim_jobs('B', 1);` (gets job 5 at once) |
| 3 | `ROLLBACK;` | |

Now recreate `claim_jobs` without `SKIP LOCKED` (`DROP FUNCTION claim_jobs; CREATE FUNCTION ...`) and repeat, finishing A with `COMMIT;` instead of `ROLLBACK;`. B *waits* for A, and once A commits, B re-checks job 2, sees it is no longer queued, and returns nothing at all. Every worker queues behind the first one: that is the throughput cliff SKIP LOCKED avoids.

## Check yourself
1. Your transfer code locks the sender's row, then the receiver's. Two opposite transfers run at once. What happens, and what's the fix?
2. When is optimistic locking (version column) better than `SELECT ... FOR UPDATE`, and when is it worse?
3. A worker claims a job with `claim_jobs`, commits, then crashes. What happens to the job, and what would you add?

<details>
<summary>Answers</summary>

1. A deadlock: each holds one row and waits for the other; Postgres aborts one after `deadlock_timeout`. Lock both rows in a fixed order (e.g. `SELECT ... WHERE id IN ($1, $2) ORDER BY id FOR UPDATE`), and still retry on `40P01`.
2. Better when conflicts are rare and the gap between read and write is long (a user editing a form), since nothing is held during that time. Worse for hot rows with frequent conflicts: most attempts fail and retry, while a short `FOR UPDATE` would just queue them.
3. It stays `running` forever because the claim was committed. Add a reaper that requeues jobs whose `locked_at` is older than a timeout (bounded by `attempts`, then `failed`), and make job handlers idempotent since a job may run twice. (Alternative: hold the row lock for the whole job inside one transaction. Crash recovery is automatic, but you keep a transaction open for the job's duration.)

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (row locks, table locks, lock queues, deadlocks, SKIP LOCKED job queues, optimistic and advisory locks), each with a drill
- [PostgreSQL: explicit locking (lock modes, conflict table)](https://www.postgresql.org/docs/current/explicit-locking.html)
- [PostgreSQL: SELECT ... FOR UPDATE / SKIP LOCKED](https://www.postgresql.org/docs/current/sql-select.html#SQL-FOR-UPDATE-SHARE)

## Next
→ [007 · Schema migrations](../007-schema-migrations/)
