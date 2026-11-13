# 007 · Deep dive: Schema migrations

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small extension of the migration in `exercise/`. `./check.sh 2-intermediate/007-schema-migrations` must still print `PASS`, and most drills add a few assertions in a scratch file `drill.sql` that you run right after the check.

How to run a drill (from `tracks/databases`, Postgres 17 as in the track README):

```bash
./check.sh 2-intermediate/007-schema-migrations \
  && docker compose exec -T db psql -U learn -d learn -v ON_ERROR_STOP=1 < drill.sql
```

`check.sh` leaves the `lesson` schema loaded, so start `drill.sql` with `SET search_path TO lesson;`. After the check, `users` has 20,001 rows, user 1's email was changed, and your trigger, index and constraint are in place. Drill assertions use the same style as `check.sql`: a `DO` block that raises `FAIL: ...`. Keep `drill.sql` out of git.

Contents:
1. [Locks, the lock queue and lock_timeout](#1-locks-the-lock-queue-and-lock_timeout)
2. [Expand and contract with two app versions](#2-expand-and-contract-with-two-app-versions)
3. [Cheap and expensive DDL](#3-cheap-and-expensive-ddl)
4. [Batched backfills](#4-batched-backfills)
5. [CREATE INDEX CONCURRENTLY](#5-create-index-concurrently)

---

## 1. Locks, the lock queue and lock_timeout

### Every statement takes a table lock
Postgres has eight table-level lock modes. You never ask for them by name in normal use; each statement takes the one it needs and holds it until the transaction ends. The ones that matter for migrations:

| Lock mode | Taken by | Blocks |
|---|---|---|
| `ACCESS SHARE` | `SELECT` | only `ACCESS EXCLUSIVE` |
| `ROW EXCLUSIVE` | `INSERT`, `UPDATE`, `DELETE` | `SHARE` and stronger |
| `SHARE UPDATE EXCLUSIVE` | `VACUUM`, `ANALYZE`, `CREATE INDEX CONCURRENTLY`, `VALIDATE CONSTRAINT` | itself and stronger, not reads or writes |
| `SHARE` | `CREATE INDEX` (plain) | writes |
| `SHARE ROW EXCLUSIVE` | `CREATE TRIGGER`, `ADD FOREIGN KEY` | writes |
| `ACCESS EXCLUSIVE` | most `ALTER TABLE` forms, `DROP`, `TRUNCATE`, `VACUUM FULL` | everything, including `SELECT` |

Note that `CREATE TRIGGER` in `1-expand.sql` blocks writes while it runs. It's instant, but it waits in the queue like any other lock.

### The lock queue
Lock requests on a table wait in a queue. A new request that conflicts with one already *waiting* queues behind it, even if it doesn't conflict with what's currently granted. So:

```
10:00:00  A: BEGIN; SELECT ... FROM users;      -- holds ACCESS SHARE, then goes idle
10:00:05  B: ALTER TABLE users ADD COLUMN x int; -- wants ACCESS EXCLUSIVE, waits for A
10:00:06  C: SELECT * FROM users WHERE id = 1;  -- conflicts with B's request: waits
10:00:06  ... every query on users now waits until A finishes
```

The `ALTER` itself would take a millisecond. The outage comes from the wait. That's why the solution sets `lock_timeout`: B gives up after 3 seconds, the queue drains, and you retry later.

### Retrying
`lock_timeout` raises SQLSTATE `55P03` (`lock_not_available`) with the message `canceling statement due to lock timeout`. Migration runners usually retry the whole step a few times with a pause. From a shell, the same idea looks like this:

```bash
for i in 1 2 3 4 5; do
  docker compose exec -T db psql -U learn -d learn -v ON_ERROR_STOP=1 \
    -c "SET lock_timeout = '3s'" \
    -c "ALTER TABLE lesson.users ADD COLUMN note text" && break
  sleep $((i * 2))
done
```

Set `lock_timeout` per session or per transaction (`SET LOCAL`), never in `postgresql.conf` for everybody. Also consider `statement_timeout` for steps that should be fast, so a migration you expected to be instant can't quietly run a rewrite for an hour.

### Seeing who blocks whom
```sql
SELECT pid, pg_blocking_pids(pid) AS blocked_by, state,
       wait_event_type, now() - xact_start AS xact_age, left(query, 60) AS query
FROM pg_stat_activity
WHERE datname = current_database() AND pid <> pg_backend_pid()
ORDER BY xact_start;
```

`pg_blocking_pids` returns the processes holding *or waiting ahead for* conflicting locks. The usual root cause is a session with `state = 'idle in transaction'` and an old `xact_start`.

### Gotchas
- **Transactional DDL cuts both ways.** Postgres lets you wrap several `ALTER`s in one transaction, and it's tempting. But every lock is held until `COMMIT`, so an `ALTER` early in a long migration transaction blocks the table for the whole migration.
- **Foreign keys lock two tables.** `ADD FOREIGN KEY` takes `SHARE ROW EXCLUSIVE` on both the table and the referenced table.
- **Advisory locks** (`pg_advisory_lock`) are how many migration tools ensure only one runner applies migrations at a time. They don't protect the table from the app.

**Drill:** reproduce the lock queue with three terminals (`docker compose exec db psql -U learn -d learn`, then `SET search_path TO lesson;` in each). A: `BEGIN; SELECT count(*) FROM users;` and leave it open. B: `ALTER TABLE users ADD COLUMN note text;` (no timeout: it hangs). C: `SELECT * FROM users WHERE id = 1;` (also hangs). In A, before committing, run the `pg_blocking_pids` query above and confirm C is blocked by B, not by A. Then `COMMIT` in A, roll back the change (`ALTER TABLE users DROP COLUMN note;`), and repeat with `SET lock_timeout = '2s';` first in B. B now fails after 2 s and C runs. Finally, add `SET lock_timeout` / `RESET lock_timeout` around the `CREATE TRIGGER` in your `1-expand.sql` too, and rerun the check.

---

## 2. Expand and contract with two app versions

### Why every intermediate schema must work for two versions
A rolling deploy replaces app instances one by one, so for minutes both the old and the new code talk to the same database. A rollback brings the old code back after the new code has already written data. So for every migration step ask: "does the previous app version still work against this schema, and does this app version still work against the previous schema?"

### Compatible and incompatible changes

| Change | Old code still works? | Safe pattern |
|---|---|---|
| Add a nullable column | yes | expand first, deploy code after |
| Add a `NOT NULL` column without default | no (old `INSERT`s fail) | add nullable, fill via trigger or default, enforce later |
| Rename a column | no | add new, sync both, switch reads, stop writing old, drop old |
| Drop a column | no, if old code reads it | stop using it in code first, drop in a later deploy |
| Change a type | often no | new column of the new type, sync, switch |
| Add a constraint | yes, unless old code writes violating rows | fix the code first, then add `NOT VALID` + `VALIDATE` |

Order matters: **expand migrations run before the code that needs them; contract migrations run after the code that stopped needing the old shape is fully deployed** (and you're sure you won't roll back past it).

### Syncing during a rename
In the rename example from the lesson, app v1 writes only `fullname` and app v2 writes only `display_name` (or both). A `BEFORE` row trigger can fill whichever side is missing. Two details make or break it:

1. **`BEFORE` triggers run before `NOT NULL` and `CHECK` constraints are checked.** So if the old column is `NOT NULL`, the trigger can fill it from the new one, and new code that never mentions the old column still inserts fine.
2. **On `UPDATE`, both columns already have values.** "Fill it if it's NULL" doesn't work. You need to know which side the statement changed: compare `NEW.x` with `OLD.x` using `IS DISTINCT FROM` and copy from the side that changed.

A `BEFORE` trigger that only assigns to `NEW` does not fire itself again, so there's no recursion problem.

### Other tools
- **A view as a shim.** Rename the table, and create a view with the old name and old column names. Simple views are automatically updatable. It works, but every query now goes through the view, and it's easy to forget it exists.
- **ORMs cache columns.** Some frameworks build `INSERT` lists from the schema they loaded at boot. A dropped column then breaks inserts from instances that started before the drop. Rails has `ignored_columns` for exactly this; check what your stack needs.
- **`SELECT *` in app code** turns "added a column" into a changed result shape. Name columns explicitly.

### Gotcha: the backfill and the trigger interact
Your trigger is `BEFORE INSERT OR UPDATE OF email`. The backfill's `UPDATE users SET email_normalized = ...` doesn't list `email`, so the trigger does not fire for it, which is good: the backfill stays cheap. (`UPDATE OF col` fires whenever `col` is in the `SET` list, even if the value doesn't change.)

**Drill:** do a second expand step for a rename, `name` → `display_name`, in a new file `exercise/5-rename-expand.sql` (it runs after the contract step). Add `display_name text` and a `BEFORE INSERT OR UPDATE` trigger so that (a) an insert that sets only `name` (app v1) gets `display_name`, (b) an insert that sets only `display_name` (app v2) gets `name`, even though `name` is `NOT NULL`, and (c) an update that changes only `name` also changes `display_name`, and vice versa. Don't backfill old rows here: an unbatched backfill would make the check's `xmin` test fail. In `drill.sql`, assert (a), (b) and (c) with inserts using emails like `'v1@drill.test'` and `'v2@drill.test'` (the unique index on `email_normalized` still applies).

---

## 3. Cheap and expensive DDL

### Three kinds of cost
An `ALTER TABLE` can be:
1. **Catalog only**: change system tables, touch no data. Instant, but still needs its lock for a moment.
2. **A scan**: read every row to check something (a constraint, `SET NOT NULL`). Reads the whole table while holding the lock.
3. **A rewrite**: write a new copy of the table and rebuild all its indexes. Takes as long as copying the table and needs disk space for the copy.

### What each change costs (Postgres 12+ unless noted)

| Change | Cost |
|---|---|
| `ADD COLUMN x text` | catalog only |
| `ADD COLUMN x text DEFAULT 'a'` (non-volatile default) | catalog only since Postgres 11: the default is stored in the catalog and returned for old rows |
| `ADD COLUMN x uuid DEFAULT gen_random_uuid()` (volatile) | rewrite |
| `ADD COLUMN ... GENERATED ALWAYS AS (...) STORED` | rewrite |
| `DROP COLUMN` | catalog only: the column is hidden, space comes back as rows are rewritten |
| `ALTER COLUMN TYPE varchar(50)` from `varchar(20)`, or `varchar(n)` to `text` | catalog only (binary-coercible) |
| `ALTER COLUMN TYPE bigint` from `integer` | rewrite, including every index on the column |
| `ALTER COLUMN SET NOT NULL` | scan, skipped if a valid `CHECK (x IS NOT NULL)` exists |
| `ADD CONSTRAINT ... CHECK (...)` | scan; with `NOT VALID`: catalog only |
| `VALIDATE CONSTRAINT` | scan, under `SHARE UPDATE EXCLUSIVE` only |
| `ADD FOREIGN KEY` | scan of the table; with `NOT VALID` + `VALIDATE`: same split |
| `ADD PRIMARY KEY` / `UNIQUE` | index build under lock; build the index `CONCURRENTLY` first, then `ADD CONSTRAINT ... USING INDEX` |

`NOT VALID` constraints are enforced for new and updated rows immediately. Only the existing rows are unchecked until `VALIDATE`.

### How to find out for sure
A rewrite gives the table a new data file. `pg_relation_filenode()` returns the file's number, so compare it before and after:

```sql
SELECT pg_relation_filenode('users');   -- e.g. 16842
ALTER TABLE users ...;
SELECT pg_relation_filenode('users');   -- same number: catalog only; a new number: rewritten
```

Try risky DDL against a production-sized copy with `\timing on`, not against 20 rows on your laptop.

### Newer versions
- Postgres 18 makes generated columns `VIRTUAL` by default. A virtual generated column is computed on read, so adding one doesn't rewrite the table, but it also can't be indexed, so it wouldn't help this lesson's lookup.
- Postgres 18 also allows `NOT NULL` constraints to be added `NOT VALID`. On 17 and earlier, use the `CHECK` constraint route from the exercise.

**Drill:** in `drill.sql`, create `ddl_probe (id integer, note varchar(20))` with 1000 rows. Write a `DO` block that stores `pg_relation_filenode('ddl_probe')`, runs one `ALTER`, and compares, for each of: `ADD COLUMN a text DEFAULT 'x'`, `ADD COLUMN b uuid DEFAULT gen_random_uuid()`, `ALTER COLUMN note TYPE varchar(50)`, `ALTER COLUMN id TYPE bigint`. Write down your prediction first, then assert it: raise `FAIL` if a change you expected to be catalog-only got a new file node, or if one you expected to rewrite didn't.

---

## 4. Batched backfills

### Why one big UPDATE hurts
`UPDATE users SET email_normalized = lower(email)` on 200M rows is one transaction that:
- holds a row lock on every row it has touched until it commits, so app updates to those rows wait;
- writes a new version of every row (lesson 011) and WAL for all of it, in one burst that replicas have to replay;
- leaves 200M dead row versions that vacuum can only remove after it commits;
- on failure at 95%, rolls back everything.

### Shape of a good backfill
- **Walk the primary key in ranges** (`id > last AND id <= last + n`). Each batch is an index range scan. Gaps in `id` just mean some batches are smaller.
- **Avoid `WHERE email_normalized IS NULL LIMIT 1000` without an index on that condition.** Each batch has to scan past all the rows already done, which makes the whole job quadratic.
- **Commit after each batch.** In SQL that means a procedure (`CALL`), since functions can't `COMMIT`.
- **Make it rerunnable.** Filtering on `email_normalized IS NULL` inside the range means a second run, or a run after a crash, only does the remaining work.
- **Pause between batches** (`pg_sleep`) and watch replica lag and autovacuum. Batch sizes of 1k to 10k rows are a common start; tune by how long one batch takes (aim for well under a second).
- **Log progress** with `RAISE NOTICE` so a long run isn't a black box.

### Procedures and COMMIT
A procedure may `COMMIT` only when it's called directly, not inside an explicit transaction block. If a migration tool wraps every file in `BEGIN ... COMMIT`, or you run the file with `psql -1`, the first `COMMIT` fails with `invalid transaction termination`. Run backfills outside the migration tool's transaction, or as a separate job.

To count rows affected by the last statement in PL/pgSQL:

```sql
GET DIAGNOSTICS n = ROW_COUNT;
```

### Gotchas
- **HOT updates.** If the column you set isn't indexed yet and the page has free space, Postgres can do a HOT update with no new index entries (lesson 011). That's one reason to build the index *after* the backfill, as the exercise does.
- **Long-running backfill = long-running process, not a long transaction.** Each batch commits, so it doesn't hold back vacuum. A single `UPDATE` would.
- **Triggers on the table fire for every backfilled row** unless they're limited (`UPDATE OF email`) or the backfill avoids them. An audit trigger can double the cost.

**Drill:** in `exercise/2-backfill.sql`, add `GET DIAGNOSTICS` after the `UPDATE`, keep a running total, and `RAISE NOTICE` it every 5 batches and once at the end. Then call the procedure a second time in the same file. The check output must show a total of 20,000 for the first call and 0 for the second, and still print `PASS` (a second call that writes nothing doesn't change any `xmin`). Finally, read your loop condition and add a comment saying what happens on an empty table, where `max(id)` is NULL: does the loop end?

---

## 5. CREATE INDEX CONCURRENTLY

### What it does
A plain `CREATE INDEX` takes a `SHARE` lock: reads continue, writes wait for the whole build. `CREATE INDEX CONCURRENTLY` takes `SHARE UPDATE EXCLUSIVE`, so reads and writes continue, at the cost of doing more work:

1. Add the index to the catalog, marked not ready, and commit.
2. Wait for every transaction that might write to the table without knowing about the index.
3. Scan the table and build the index, and commit.
4. Wait again, then do a second scan to add rows written during the first one.
5. Wait for transactions with snapshots older than that scan, then mark the index valid.

Each "wait" is for *other* transactions to end. A long-running report or an `idle in transaction` session stalls the build, which is the "hangs at the index step" tip in the lesson. Watch progress in `pg_stat_progress_create_index` (Postgres 12+); its `phase` column shows, for example, `waiting for old snapshots`.

### Rules
- It can't run inside a transaction block. Many migration tools wrap each migration in a transaction; they all have a switch to turn that off for one migration.
- Only one `SHARE UPDATE EXCLUSIVE` holder at a time: it waits for, and blocks, `VACUUM` and other concurrent builds on the same table.
- It isn't supported on a partitioned table's parent (true through Postgres 17; lesson 010). Use `CREATE INDEX ... ON ONLY parent`, build each partition's index concurrently, then `ALTER INDEX ... ATTACH PARTITION`.

### When it fails
A deadlock, a cancel or a uniqueness violation leaves the index in the catalog with `pg_index.indisvalid = false`. It isn't used for queries, but writes keep maintaining it, so it costs you on every insert. Find them with:

```sql
SELECT indexrelid::regclass FROM pg_index WHERE NOT indisvalid;
```

Fix the cause, then `DROP INDEX CONCURRENTLY` and build again (or `REINDEX INDEX CONCURRENTLY`, Postgres 12+).

For a unique index there's one more subtlety: uniqueness is already enforced against other transactions from the start of the second scan. So a concurrent build can make app inserts fail with duplicate-key errors even if the build itself fails later.

### Turning the index into a constraint
A unique index enforces uniqueness on its own. If you want a named constraint (for `ON CONFLICT ON CONSTRAINT`, or for documentation), attach the existing index instead of building another:

```sql
ALTER TABLE users ADD CONSTRAINT users_email_normalized_key
    UNIQUE USING INDEX users_email_normalized_idx;  -- renames the index to the constraint name
```

That's a short `ACCESS EXCLUSIVE` lock with no build. Use `lock_timeout`.

**Drill:** in `drill.sql`, assert two things after the check. First, that a lookup uses your index: run `EXPLAIN (FORMAT JSON) SELECT id FROM users WHERE email_normalized = lower('User42@Example.com')` into a `json` variable in a `DO` block and raise `FAIL` unless the text contains `users_email_normalized_idx`. Second, that the index rejects a case-only duplicate: inside a `BEGIN ... EXCEPTION WHEN unique_violation` sub-block, insert a user with email `'USER42@example.com'` and raise `FAIL` if no error occurs. Then break it on purpose once: in a psql session, `DROP INDEX CONCURRENTLY users_email_normalized_idx;`, `UPDATE users SET email = 'User3@Example.com' WHERE id = 2;`, and run your `3-index.sql` statement by hand. Find the `INVALID` index with the `pg_index` query above, then drop it and rerun the check.

---

## Further reading
- [PostgreSQL: explicit locking (table-level lock modes)](https://www.postgresql.org/docs/current/explicit-locking.html)
- [PostgreSQL: ALTER TABLE (notes on rewrites and lock levels)](https://www.postgresql.org/docs/current/sql-altertable.html)
- [PostgreSQL: CREATE INDEX, building indexes concurrently](https://www.postgresql.org/docs/current/sql-createindex.html#SQL-CREATEINDEX-CONCURRENTLY)
- [PostgreSQL: CREATE PROCEDURE](https://www.postgresql.org/docs/current/sql-createprocedure.html) and [transaction management in PL/pgSQL](https://www.postgresql.org/docs/current/plpgsql-transactions.html)
- [PostgreSQL: progress reporting](https://www.postgresql.org/docs/current/progress-reporting.html)
- [Strong Migrations](https://github.com/ankane/strong_migrations)

Back to [the lesson](README.md).
