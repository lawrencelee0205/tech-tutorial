# 011 · Deep dive: MVCC and WAL internals

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small extension of `exercise/internals.sql`. `./check.sh 3-advanced/011-mvcc-and-wal-internals` must still print `PASS`, and most drills add a few assertions in a scratch file `drill.sql` that you run right after the check.

How to run a drill (from `tracks/databases`, Postgres 17 as in the track README):

```bash
./check.sh 3-advanced/011-mvcc-and-wal-internals \
  && docker compose exec -T db psql -U learn -d learn -v ON_ERROR_STOP=1 < drill.sql
```

`check.sh` leaves the `lesson` schema loaded, so start `drill.sql` with `SET search_path TO lesson, public;` (`public` in case `pgstattuple` lives there). After the check, `accounts` has just been vacuumed, `events_logged` and `events_unlogged` have each been updated once (10,000 dead tuples each, autovacuum off), and `never_touched` exists. `psql < drill.sql` runs each statement in its own transaction, so `VACUUM` and `CHECKPOINT` work there. Drill assertions use the same style as `check.sql`: a `DO` block that raises `FAIL: ...`. Keep `drill.sql` out of git.

Contents:
1. [Row versions and HOT updates](#1-row-versions-and-hot-updates)
2. [Snapshots and visibility](#2-snapshots-and-visibility)
3. [VACUUM, the visibility map and freezing](#3-vacuum-the-visibility-map-and-freezing)
4. [The xmin horizon](#4-the-xmin-horizon)
5. [WAL, checkpoints and full-page writes](#5-wal-checkpoints-and-full-page-writes)
6. [Where to look](#6-where-to-look)

---

## 1. Row versions and HOT updates

### What's in a tuple
Each row version on a heap page has a header with, among other things:

| Field | Meaning |
|---|---|
| `xmin` | transaction that inserted this version |
| `xmax` | transaction that deleted or updated it, **or locked it** (`SELECT ... FOR UPDATE` also sets `xmax`) |
| `cmin`/`cmax` | command number within the inserting/deleting transaction |
| `ctid` | for the current version, its own `(page, item)`; for an old version, a pointer to the next one |
| infomask bits | hint bits ("xmin is known committed"), lock flags, HOT flags |

So `xmax <> 0` doesn't mean "deleted". It may be a row lock, or a deleter that rolled back. Visibility always also asks whether that transaction committed.

### An UPDATE is an INSERT plus a delete mark
The new version goes wherever there's room, normally a new `ctid`. Every index on the table then needs a new entry pointing at it, even indexes on columns that didn't change. That's the main write cost of updates in Postgres.

### HOT: heap-only tuples
An update can skip the index entries when **both**:
1. no column used by an index changed (since Postgres 16, columns only in BRIN indexes don't count), and
2. the new version fits on the **same page** as the old one.

The old version then points to the new one inside the page, and indexes keep pointing at the old item. Later, any query or vacuum that visits the page can prune the dead chain without touching indexes.

To make room for HOT updates on update-heavy tables, lower the fillfactor:

```sql
ALTER TABLE accounts SET (fillfactor = 80);   -- applies to newly written pages
```

`pg_stat_user_tables.n_tup_hot_upd / n_tup_upd` is the HOT ratio. Postgres 16 added `n_tup_newpage_upd`, the updates that had to move to another page.

### Gotcha: the extra index costs updates
Adding an index on a frequently updated column (like `updated_at`) turns HOT updates into non-HOT ones. Every update then writes to every index. Check the HOT ratio before and after adding an index to a hot table.

**Drill:** in `drill.sql`, create `hot_demo (id integer PRIMARY KEY, n integer NOT NULL) WITH (fillfactor = 30, autovacuum_enabled = false)` with 1,000 rows. In one `DO` block, run `UPDATE hot_demo SET n = n + 1;`, then read `n_tup_upd` and `n_tup_hot_upd` for `hot_demo` from `pg_stat_xact_user_tables` (it shows the current transaction's counts). Raise `FAIL` unless at least 90% were HOT. In a second `DO` block, update `id = id + 100000` and assert that none of those updates were HOT. Then repeat the first block on a copy with the default fillfactor and compare.

---

## 2. Snapshots and visibility

### A snapshot is three things
```sql
SELECT pg_current_snapshot();   -- e.g. 1050:1056:1051,1053   (Postgres 13+)
```

- `xmin` (1050): every transaction below this is finished; its outcome is final.
- `xmax` (1056): every transaction from here up hadn't started yet; treat it as in progress.
- `xip` list (1051, 1053): transactions in between that were still running.

A version is visible if its `xmin` committed and is "in the past" for this snapshot, and its `xmax` is empty, aborted, or not yet in the past. The commit status of each transaction comes from the commit log (`pg_xact`), cached on the tuple as hint bits the first time someone checks. That's why the first `SELECT` after a big load can write pages: it's setting hint bits.

### When snapshots are taken
| Isolation level | Snapshot |
|---|---|
| `READ COMMITTED` (default) | a new one for **each statement** |
| `REPEATABLE READ`, `SERIALIZABLE` | one for the **whole transaction**, taken at its first query |

That's why lesson 005's `REPEATABLE READ` transaction keeps seeing old data, and why it keeps old versions alive for vacuum (section 4).

### Transaction ids
- A transaction gets an id only when it first writes. Read-only transactions have none (`pg_current_xact_id_if_assigned()` returns NULL).
- `pg_current_xact_id()` (Postgres 13+) returns a 64-bit `xid8` that includes the epoch. The `xmin`/`xmax` columns are 32-bit `xid`s that wrap around (section 3).
- **Subtransactions get their own xids.** Each `SAVEPOINT`, and each PL/pgSQL `BEGIN ... EXCEPTION` block that writes, creates one. Rows written there carry the subtransaction's xid in `xmin`, not the top-level one. Many subtransactions in one transaction (more than 64 per backend) also make visibility checks slower for everybody.

**Drill:** in `drill.sql`, write a `DO` block that inserts a row into `accounts` with `RETURNING xmin INTO x` and asserts that `x::text::bigint` equals `pg_current_xact_id()::text::bigint % 4294967296` (the low 32 bits). Then, still in the same block, insert a second row inside a `BEGIN ... EXCEPTION WHEN others THEN NULL; END` sub-block, capture its `xmin` too, and assert it is *different*: the sub-block ran as a subtransaction. `RAISE NOTICE` `pg_current_snapshot()` before the block ends.

---

## 3. VACUUM, the visibility map and freezing

### What a plain VACUUM does
1. Scans heap pages that aren't marked all-visible, and finds versions dead to every snapshot.
2. Removes index entries pointing at them (one pass over each index), then marks the heap items free.
3. Records free space in the free space map (FSM), so inserts can reuse it.
4. Sets bits in the **visibility map**: *all-visible* (every tuple visible to everyone, so index-only scans can skip the heap) and *all-frozen* (nothing left to freeze).
5. **Freezes** old tuples (section below).
6. Truncates empty pages **at the end** of the table, if it can briefly get an `ACCESS EXCLUSIVE` lock. Free space anywhere else stays in the file.

It runs with `SHARE UPDATE EXCLUSIVE`, so reads and writes continue.

### When autovacuum runs
A table is vacuumed when

```
n_dead_tup > autovacuum_vacuum_threshold + autovacuum_vacuum_scale_factor × reltuples
               (default 50)                   (default 0.2)
```

and, since Postgres 13, also after enough inserts (`autovacuum_vacuum_insert_threshold` 1000 + `autovacuum_vacuum_insert_scale_factor` 0.2), so insert-only tables get their visibility map set. With 20%, a 1-billion-row table waits for 200 million dead rows (Postgres 18 caps the threshold with `autovacuum_vacuum_max_threshold`, default 100 million). For big tables, set per-table values:

```sql
ALTER TABLE events SET (autovacuum_vacuum_scale_factor = 0.01);
```

Autovacuum also throttles itself (`autovacuum_vacuum_cost_limit`, `autovacuum_vacuum_cost_delay`, 2 ms since Postgres 12). On fast disks the throttle is often what makes it "not keep up".

### Freezing and wraparound
`xid`s are 32 bits and compared in a circle: about 2 billion are "the past" and 2 billion "the future". A tuple whose `xmin` gets more than ~2 billion transactions old would suddenly look like it's from the future. Vacuum prevents this by **freezing**: marking a tuple as visible to everybody regardless of its `xmin`.

- `age(relfrozenxid)` in `pg_class` and `age(datfrozenxid)` in `pg_database` show how far each table and database is from trouble.
- At `autovacuum_freeze_max_age` (default 200 million), autovacuum runs an aggressive anti-wraparound vacuum, even if autovacuum is disabled for the table. Unlike normal autovacuum, it isn't cancelled automatically when it blocks a lock request.
- Near the limit, Postgres warns, and finally refuses to assign new transaction ids until the database is vacuumed. That's a write outage.

### VACUUM FULL and friends
`VACUUM FULL` (and `CLUSTER`) rewrite the table compactly under `ACCESS EXCLUSIVE`: no reads or writes for the duration, and it needs space for the copy. `pg_repack` does the same online with triggers and a short final lock. Usually you need neither; reused free space keeps a table at a stable size.

**Drill:** add a view `vacuum_due (relname, n_dead_tup, threshold, due)` to `exercise/internals.sql`. Compute `threshold` from `current_setting('autovacuum_vacuum_threshold')` and `current_setting('autovacuum_vacuum_scale_factor')` (cast them) and `pg_class.reltuples`, treating a negative `reltuples` (never vacuumed or analyzed, Postgres 14+) as 0. It ignores per-table settings, which is fine for a drill. In `drill.sql`, assert that `events_logged` is due and `accounts` is not. Then explain in a comment why autovacuum still won't touch `events_logged` (look at `setup.sql`).

---

## 4. The xmin horizon

### One horizon for the whole server
Vacuum may only remove a version if *no* snapshot anywhere might still need it. The oldest `xmin` that anything still needs is the **xmin horizon**. It's computed across:

| Holder | Where to see it |
|---|---|
| sessions with an open snapshot or transaction | `pg_stat_activity.backend_xmin`, `backend_xid`, `xact_start`, `state` |
| prepared transactions (two-phase commit) | `pg_prepared_xacts` |
| replication slots | `pg_replication_slots.xmin`, `catalog_xmin` |
| standby queries with `hot_standby_feedback = on` | they show up as the walsender's `backend_xmin` and the physical slot's `xmin` |

For ordinary tables, only sessions connected to the same database count, while a replication slot's `xmin` holds the horizon back in every database. A transaction in database A that's been open for 6 hours blocks vacuum for every table in A.

### Reading VACUUM VERBOSE
Since Postgres 15, `VACUUM VERBOSE` prints a line like `removable cutoff: 1234, which was 5678 XIDs old when operation ended`, and a count of tuples that are dead but `not yet removable`. A large XID age there means something is holding the horizon back.

### Guards
```sql
ALTER DATABASE app SET idle_in_transaction_session_timeout = '5min';
ALTER DATABASE app SET transaction_timeout = '1h';        -- Postgres 17+
```

`idle_in_transaction_session_timeout` ends sessions that sit in an open transaction. `transaction_timeout` caps the whole transaction. Long reports belong on a replica without `hot_standby_feedback`, or split into shorter transactions, not in a multi-hour transaction on the primary. (`old_snapshot_threshold`, an older mechanism, was removed in Postgres 17.)

**Drill:** add a view `horizon_holders (kind, holder, xmin_age)` to `exercise/internals.sql` as a `UNION ALL` of three parts: sessions from `pg_stat_activity` with a non-NULL `backend_xmin` (`kind = 'session'`, `holder` = pid and state as text, `xmin_age = age(backend_xmin)`), slots from `pg_replication_slots` (`'slot'`, using `xmin` or else `catalog_xmin`, skipping slots with neither), and `pg_prepared_xacts` (`'prepared'`, `age(transaction)`). Order by `xmin_age DESC`. Then do the lesson's two-terminal experiment again: with terminal A in an open `REPEATABLE READ` transaction, `SELECT * FROM horizon_holders;` in B must list A's session at the top, and its age grows by one for each `UPDATE accounts ...` you run in B (each autocommitted `UPDATE` uses up one transaction id), until A commits and the row disappears.

---

## 5. WAL, checkpoints and full-page writes

### The write path
1. A change is described in a WAL record and inserted into WAL buffers in shared memory. The data page is changed in shared buffers and marked dirty.
2. At `COMMIT`, WAL up to the commit record is flushed to disk (`fsync`). That's the durable moment. Concurrent commits share one flush (group commit).
3. Dirty data pages are written later, by the background writer or at a **checkpoint**.
4. After a crash, recovery replays WAL from the last checkpoint's redo point.

### Checkpoints
A checkpoint writes all dirty pages, so WAL older than it is no longer needed for crash recovery. It happens every `checkpoint_timeout` (default 5 min) or when `max_wal_size` (default 1 GB) of WAL has been written since the last one, whichever comes first. Writes are spread over `checkpoint_completion_target` (0.9 since Postgres 14) of the interval. Checkpoints triggered by size rather than time suggest `max_wal_size` is too small; Postgres logs a warning about checkpoints occurring too frequently.

### Full-page writes
An 8 kB page written to disk could be torn by a crash (half old, half new). So with `full_page_writes = on` (the default), the **first change to each page after a checkpoint** logs the whole page image (an FPI) in WAL. Consequences:
- Right after a checkpoint, WAL volume jumps. More frequent checkpoints mean more FPIs.
- `wal_compression` compresses FPIs (`pglz`, and `lz4` or `zstd` since Postgres 15 if built with them).
- With data checksums or `wal_log_hints`, even setting hint bits can log an FPI.

### Measuring WAL
- `EXPLAIN (ANALYZE, WAL)` (Postgres 13+) shows `WAL: records=... fpi=... bytes=...` per node.
- `pg_stat_wal` (Postgres 14+) has server-wide `wal_records`, `wal_fpi`, `wal_bytes`.
- `pg_waldump` decodes WAL files record by record.

### UNLOGGED tables
They skip WAL entirely: faster writes, but after a crash they're truncated to empty, and they're not replicated (they exist on a standby but can't be read there). `ALTER TABLE ... SET LOGGED` writes the whole table to WAL. Good for caches and scratch data you can rebuild.

**Drill:** add `wal_fpi(p_sql text) RETURNS bigint` to `exercise/internals.sql`: run `EXPLAIN (ANALYZE, WAL, FORMAT JSON)` on `p_sql` and return the top node's `"WAL FPI"`. In `drill.sql`, create `wal_demo (id integer PRIMARY KEY, n integer NOT NULL)` with 10,000 rows, run `CHECKPOINT;` as its own statement, then in one `DO` block measure `UPDATE wal_demo SET n = n + 1` twice. Assert the first has at least 20 FPIs and the second fewer than a quarter of that, and `RAISE NOTICE` both. (A timed checkpoint could land between the two; if the assertion fails once, run it again.)

---

## 6. Where to look

### A short map

| Question | Look at |
|---|---|
| Which tables have many dead tuples, when were they vacuumed? | `pg_stat_user_tables` (`n_dead_tup`, `last_autovacuum`, `autovacuum_count`) |
| Exactly how bloated is this table? | `pgstattuple(t)` (reads every page) or `pgstattuple_approx(t)` (uses the visibility map, much cheaper) |
| Is a vacuum running, and where is it? | `pg_stat_progress_vacuum` |
| What's holding the horizon? | `pg_stat_activity`, `pg_replication_slots`, `pg_prepared_xacts` (section 4) |
| How close to wraparound? | `age(datfrozenxid)` in `pg_database`, `age(relfrozenxid)` in `pg_class` |
| How much WAL, how many FPIs? | `pg_stat_wal`, `pg_current_wal_lsn()` over time |
| How much I/O, by whom? | `pg_stat_io` (Postgres 16+) |
| Are index-only scans really index-only? | `Heap Fetches` in `EXPLAIN ANALYZE`; `pg_visibility` extension |

### Approximate vs exact
`pg_stat_*` views are counters, updated asynchronously and approximately. `n_dead_tup` is an estimate maintained from activity, good for trends and alerts. `pgstattuple` is exact but reads the whole table, so don't run it every minute on a 500 GB table.

### Bloat in numbers
`pgstattuple` returns `table_len`, `tuple_percent`, `dead_tuple_percent` and `free_percent`. After a successful vacuum, dead space becomes free space: `dead_tuple_percent` drops and `free_percent` rises, while `table_len` stays the same unless the free pages were at the end.

**Drill:** in `drill.sql`, create `bloat_demo (id integer, pad text) WITH (autovacuum_enabled = false)` with 10,000 rows and `pad = repeat('x', 100)`. Record `pg_relation_size('bloat_demo')` in a one-row helper table. Delete every second row (`id % 2 = 0`), run `VACUUM bloat_demo;`, and assert in a `DO` block that the size is unchanged, `pgstattuple('bloat_demo')` reports 0 dead tuples, and `free_percent` is above 30. Then delete every row with `id > 5000`, vacuum again, and assert the file got *smaller*: the empty pages were at the end, so vacuum could truncate them.

---

## Further reading
- [PostgreSQL: MVCC introduction](https://www.postgresql.org/docs/current/mvcc-intro.html)
- [PostgreSQL: routine vacuuming (including wraparound)](https://www.postgresql.org/docs/current/routine-vacuuming.html)
- [PostgreSQL: heap-only tuples (HOT)](https://www.postgresql.org/docs/current/storage-hot.html)
- [PostgreSQL: WAL configuration and internals](https://www.postgresql.org/docs/current/wal-configuration.html)
- [PostgreSQL: pgstattuple](https://www.postgresql.org/docs/current/pgstattuple.html)
- [The Internals of PostgreSQL](https://www.interdb.jp/pg/)

Back to [the lesson](README.md).
