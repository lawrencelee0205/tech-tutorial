# 010 · Deep dive: Partitioning

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small extension of `exercise/partitioning.sql`. `./check.sh 3-advanced/010-partitioning` must still print `PASS`, and most drills add a few assertions in a scratch file `drill.sql` that you run right after the check.

How to run a drill (from `tracks/databases`, Postgres 17 as in the track README):

```bash
./check.sh 3-advanced/010-partitioning \
  && docker compose exec -T db psql -U learn -d learn -v ON_ERROR_STOP=1 < drill.sql
```

`check.sh` leaves the `lesson` schema loaded, so start `drill.sql` with `SET search_path TO lesson;`. After the check, `measurements` has partitions for January to April 2025 plus `measurements_default`, which holds two rows (the December 2024 and May 2025 readings). Drill assertions use the same style as `check.sql`: a `DO` block that raises `FAIL: ...`. Keep `drill.sql` out of git.

Contents:
1. [Declarative partitioning](#1-declarative-partitioning)
2. [Partition pruning](#2-partition-pruning)
3. [Retention: detach and drop](#3-retention-detach-and-drop)
4. [Keys, constraints and indexes](#4-keys-constraints-and-indexes)
5. [Creating partitions ahead and the default partition](#5-creating-partitions-ahead-and-the-default-partition)
6. [When not to partition](#6-when-not-to-partition)

---

## 1. Declarative partitioning

### Three strategies
```sql
-- RANGE: time series, ids. Lower bound inclusive, upper bound exclusive.
CREATE TABLE events (...) PARTITION BY RANGE (created_at);
CREATE TABLE events_2025_01 PARTITION OF events
    FOR VALUES FROM ('2025-01-01 00:00+00') TO ('2025-02-01 00:00+00');

-- LIST: a small set of known values.
CREATE TABLE accounts (...) PARTITION BY LIST (region);
CREATE TABLE accounts_eu PARTITION OF accounts FOR VALUES IN ('eu-west', 'eu-central');

-- HASH: spread rows evenly when there's no natural range (Postgres 11+).
CREATE TABLE sessions (...) PARTITION BY HASH (user_id);
CREATE TABLE sessions_0 PARTITION OF sessions FOR VALUES WITH (MODULUS 4, REMAINDER 0);
-- ... and REMAINDER 1, 2, 3
```

Range bounds can use `MINVALUE` and `MAXVALUE`, and multi-column keys (`PARTITION BY RANGE (tenant_id, created_at)`) compare bounds like row values. A partition can itself be partitioned (sub-partitioning), for example by month, then by hash of `device_id`.

### Partitions are real tables
The parent (`relkind = 'p'`) has no storage. Each partition is an ordinary table you can query, index, vacuum and even `COPY` into directly. Rows inserted through the parent are routed by their key. An `UPDATE` that changes the key moves the row to the right partition (Postgres 11+), internally as a delete plus an insert.

To see where rows live:

```sql
SELECT tableoid::regclass AS partition, count(*)
FROM measurements GROUP BY 1 ORDER BY 1;
```

### Inspecting the tree
```sql
SELECT relid, parentrelid, isleaf, level FROM pg_partition_tree('measurements');  -- Postgres 12+
SELECT c.relname, pg_get_expr(c.relpartbound, c.oid) AS bound
FROM pg_inherits i JOIN pg_class c ON c.oid = i.inhrelid
WHERE i.inhparent = 'measurements'::regclass;
```

In psql, `\d+ measurements` lists partitions with their bounds.

### Gotcha: time zones in bounds
A `timestamptz` bound written without a zone (`'2025-02-01'`) is read in the session's `TimeZone` *when the partition is created*. Create partitions from a session in a different zone, and your "months" start at a different instant. Always write the zone, as the exercise does.

**Drill:** add a view `partition_bounds (partition, bound)` to `exercise/partitioning.sql` that lists every leaf partition of `measurements` with `pg_get_expr(relpartbound, oid)` (use `pg_partition_tree` joined to `pg_class`, and keep only `isleaf`). In `drill.sql`, assert that it has 5 rows after the check, that the bound of `measurements_default` is `'DEFAULT'`, and that the bound of `measurements_2025_02` mentions both `2025-02-01` and `2025-03-01`. (`pg_get_expr` prints `timestamptz` bounds in the session's `TimeZone`; the lesson container runs in UTC.)

---

## 2. Partition pruning

### Two moments to prune
- **At planning time**, when the `WHERE` compares the key with constants. Pruned partitions don't appear in the plan at all.
- **At execution time** (Postgres 11+), when the values are only known later: parameters of a prepared statement, `now()` and other stable functions, or values from a join or subquery. `EXPLAIN` then shows `Subplans Removed: N` under the `Append` node, and partitions skipped during the run show as `(never executed)` with `EXPLAIN ANALYZE`.

`enable_partition_pruning` (on by default) controls both.

### What can be pruned
| `WHERE` clause | Pruned? |
|---|---|
| `recorded_at >= '2025-02-01 00:00+00' AND recorded_at < '2025-03-01 00:00+00'` | yes, at planning |
| `recorded_at >= now() - interval '1 day'` | yes, at execution start |
| `recorded_at = ANY ($1)` | yes |
| `date_trunc('month', recorded_at) = '2025-02-01'` | no: the key is inside a function |
| `recorded_at::date = '2025-02-10'` | no |
| `device_id = 3` | no: not the partition key |

If you partition by an expression (`PARTITION BY RANGE ((payload->>'day'))`), queries must use that same expression.

### Partition-wise joins and aggregates
When two tables are partitioned the same way, `enable_partitionwise_join` lets Postgres join matching partitions pairwise, and `enable_partitionwise_aggregate` aggregates per partition. Both are **off** by default because they increase planning time. They help large analytical queries; leave them off for short OLTP queries.

### Gotchas
- A query that can't be pruned visits *every* partition's index. With 1,000 partitions, a lookup by `device_id` does 1,000 index probes, which is slower than one probe in an unpartitioned table.
- The default partition can never be pruned for a range that falls outside the other partitions. That's one more reason to keep it empty.

**Drill:** in `drill.sql`, write a `DO` block that runs `EXPLAIN (FORMAT JSON)` on two queries for February and checks the plan text. Raise `FAIL` unless the plan of `SELECT count(*) FROM measurements WHERE date_trunc('month', recorded_at) = '2025-02-01 00:00+00'` mentions `measurements_2025_01` (not pruned), and unless the plan of the same count with the sargable range from the table above does not. Then, by hand, run `EXPLAIN SELECT count(*) FROM measurements WHERE recorded_at >= now() - interval '1 day';` and find `Subplans Removed`. Which partition is left, and why?

---

## 3. Retention: detach and drop

### Why DELETE is the wrong tool
`DELETE FROM measurements WHERE recorded_at < '2024-01-01'` on a billion rows marks every row dead, writes WAL for each, and leaves the space for vacuum to reclaim slowly. Dropping a partition removes its files: almost no WAL, no dead tuples, and the disk space comes back at once.

### Lock levels

| Command | Lock on the parent | Notes |
|---|---|---|
| `DROP TABLE measurements_2024_01` | `ACCESS EXCLUSIVE` | brief, but blocks all queries on the parent while it waits |
| `ALTER TABLE ... DETACH PARTITION p` | `ACCESS EXCLUSIVE` | brief; `p` becomes a normal table |
| `ALTER TABLE ... DETACH PARTITION p CONCURRENTLY` (Postgres 14+) | `SHARE UPDATE EXCLUSIVE` | two transactions; can't run in a transaction block; **not allowed if the parent has a default partition** |
| `ALTER TABLE ... ATTACH PARTITION p FOR VALUES ...` | `SHARE UPDATE EXCLUSIVE` (Postgres 12+) | scans `p` to check its rows fit, unless a matching `CHECK` constraint exists |

The default-partition restriction matters for this lesson's table: with `measurements_default` present, `DETACH ... CONCURRENTLY` fails, and you're back to a short `ACCESS EXCLUSIVE`. Use `lock_timeout` and retry, as in lesson 007. If a concurrent detach is interrupted, `ALTER TABLE ... DETACH PARTITION p FINALIZE` completes it.

### Archive before dropping
A detached partition is an ordinary table. That makes archiving easy: `pg_dump -t lesson.measurements_2024_01`, or `COPY ... TO` a file, check the file, then drop the table. Some teams keep detached partitions for a while on cheaper storage (`ALTER TABLE ... SET TABLESPACE`, which rewrites it) before dropping.

### Gotchas
- Retention by partition is only as fine-grained as the partitions. With monthly partitions, "keep 90 days" really means "keep 3 to 4 months".
- A scheduled retention job is code that deletes data. Make it refuse to drop anything newer than the retention window, whatever its input.

**Drill:** add `drop_months_before(p_cutoff date) RETURNS integer` to `exercise/partitioning.sql`. It detaches and drops every partition named `measurements_YYYY_MM` whose month ends on or before `p_cutoff`, leaves `measurements_default` alone, and returns how many it dropped. Find the partitions with `pg_partition_tree` or `pg_inherits`, and parse the month from the name with `to_date(substr(relname, 14), 'YYYY_MM')`. Filter names with `relname ~ '^measurements_[0-9]{4}_[0-9]{2}$'` first (in a subquery or a loop), because `to_date` raises an error on `'default'`. In `drill.sql`, call `create_month_partition('2024-11-01')`, then assert that `drop_months_before('2024-12-01')` returns 1, that `to_regclass('measurements_2024_11')` is NULL, and that `measurements_2025_01` still exists. Use November, not December: a December partition would take the December reading out of the default.

---

## 4. Keys, constraints and indexes

### Unique means "unique within a partition"
There are no global indexes in Postgres. Each partition has its own index, and an index can only see its own rows. So a primary key or unique constraint on a partitioned table **must include all partition key columns**: then two equal keys always land in the same partition, where one index can catch them. `(device_id, recorded_at)` qualifies. `UNIQUE (device_id)` alone is rejected.

If you need global uniqueness of a column that isn't the key (say, an `event_id` uuid), the options are: include the partition key in the uniqueness rule, enforce it in a separate unpartitioned table of `(event_id)`, or accept the risk with uuids.

### Indexes on the parent
`CREATE INDEX ON measurements (value)` creates a *partitioned index*: one index per existing partition, and one automatically on every partition created later. But you can't build it `CONCURRENTLY` on the parent. The online recipe:

```sql
CREATE INDEX measurements_value_idx ON ONLY measurements (value);  -- invalid, no children yet
CREATE INDEX CONCURRENTLY measurements_2025_01_value_idx ON measurements_2025_01 (value);
ALTER INDEX measurements_value_idx ATTACH PARTITION measurements_2025_01_value_idx;
-- ... for each partition; the parent index becomes valid when all are attached
```

### Foreign keys
- From a partitioned table to a normal table: supported (Postgres 11+).
- To a partitioned table: supported since Postgres 12. The referenced columns need a unique constraint, which again includes the partition key.

### Gotcha: ON CONFLICT
`INSERT ... ON CONFLICT (device_id, recorded_at) DO UPDATE` works, because the arbiter is a unique index that includes the key. An upsert on a column set without the partition key can't have a matching unique index, so it can't be written.

**Drill:** in `drill.sql`: (a) inside a `BEGIN ... EXCEPTION WHEN unique_violation` sub-block, insert a reading that already exists (`device_id` 1 at `'2025-01-01 00:00+00'`) and raise `FAIL` if it succeeds; (b) in a `BEGIN ... EXCEPTION WHEN others` sub-block, try `ALTER TABLE measurements ADD CONSTRAINT m_device_uq UNIQUE (device_id)`, and raise `FAIL` unless it errors (`RAISE NOTICE '%', SQLERRM;` to read why); (c) run `CREATE INDEX measurements_value_idx ON measurements (value);`, then `create_month_partition('2025-06-01')`, and assert that `measurements_2025_06` has an index (`pg_indexes WHERE tablename = 'measurements_2025_06'`, more than the primary key's one).

---

## 5. Creating partitions ahead and the default partition

### Never let data arrive before its partition
Without a matching partition and without a default, an `INSERT` fails with `no partition of relation "measurements" found for row`. That's an outage for a write path. So create partitions in advance:
- a scheduled job (cron, `pg_cron`, the app's scheduler) that calls `create_month_partition(now() + interval '1 month')` daily, so there's always a buffer;
- or `pg_partman`, which creates ahead ("premake") and can also handle retention.

Alert if the next partition doesn't exist a few days before it's needed.

### The default partition is a safety net with a catch
With a default partition, early or late data doesn't fail; it lands there. But when you later create the proper partition, Postgres must make sure no row in the default belongs to the new range. It scans the default (holding a lock on it), and if any row matches, creation fails with an error that the default partition's updated constraint would be violated.

The fix is to move the rows in one transaction:
1. copy the matching rows out of the default (into a temp table),
2. delete them from the default,
3. create the partition,
4. insert the rows back through the parent, so they're routed into the new partition.

Keep the default small: a large default makes every partition creation scan it, and it's never pruned for out-of-range queries.

### How many partitions?
- In Postgres 17, every partition that isn't pruned at planning time is opened and locked for the query. Thousands of partitions mean slow planning, and lock table use can hit `max_locks_per_transaction` (default 64, multiplied by connections). The error says `out of shared memory` with a hint to raise that setting.
- Each partition has its own indexes, statistics and autovacuum work.
- Rule of thumb from the lesson: millions to hundreds of millions of rows per partition, dozens to a few hundred partitions. Choose the interval (day, week, month) to land there.

**Drill:** add `move_out_of_default(p_month date) RETURNS bigint` to `exercise/partitioning.sql`, following the four steps above (use `CREATE TEMP TABLE ... AS SELECT` and drop it at the end), and call your `create_month_partition` in step 3. It returns the number of rows moved. In `drill.sql`: insert three readings for January 2030 (they go to the default); in a `BEGIN ... EXCEPTION WHEN others` sub-block, assert that `create_month_partition('2030-01-01')` fails; then assert `move_out_of_default('2030-01-01')` returns 3, `measurements_2030_01` holds 3 rows, and `measurements_default` holds 2 again. Finish with `DROP TABLE measurements_2030_01;`.

---

## 6. When not to partition

### What partitioning does and doesn't buy

| Goal | Partitioning helps? | Often better |
|---|---|---|
| Delete old data cheaply | **yes**, the main reason | batched `DELETE` if volume is small |
| Faster queries on recent data | sometimes, via pruning | a B-tree or BRIN index |
| Smaller indexes, faster vacuum per table | yes | tuning autovacuum per table |
| Faster lookups by id | no, often slower | a plain index |
| Spread load across disks or servers | no (same server) | sharding (e.g. Citus), which is a different tool |

### BRIN: the cheap alternative for time series
Rows in append-only time series are physically stored in time order. A BRIN index stores just the min and max of each range of pages (128 pages by default), so it's tiny and still lets a range query skip most of the table:

```sql
CREATE INDEX ON events USING brin (created_at);
```

It works well while insert order matches time order. Late-arriving or updated rows widen the ranges, and it gets less precise.

### Costs of partitioning
- Every unique key must include the partition key.
- Queries that don't filter on the key get slower.
- Partitions must be created and dropped by a job that must not fail.
- Changing the partition key later means rewriting the whole table.

Partition when you know the retention rule and the main query filter, and both use the same column. Otherwise, wait.

**Drill:** in `drill.sql`, build an unpartitioned copy: `CREATE TABLE measurements_flat (LIKE measurements INCLUDING ALL);`, fill it with `INSERT ... SELECT * FROM measurements ORDER BY recorded_at`, and add a BRIN index on `recorded_at`. Assert that the BRIN index is less than a tenth of the size of the copy's primary key index (`pg_relation_size(...)`; find both index names in `pg_indexes`). Then compare `EXPLAIN (ANALYZE, BUFFERS)` of a February `avg(value)` query on `measurements` and on `measurements_flat` (run `ANALYZE measurements_flat` first), and note the buffer counts.

---

## Further reading
- [PostgreSQL: table partitioning (including pruning and best practices)](https://www.postgresql.org/docs/current/ddl-partitioning.html)
- [PostgreSQL: CREATE TABLE, PARTITION OF](https://www.postgresql.org/docs/current/sql-createtable.html)
- [PostgreSQL: ALTER TABLE, ATTACH and DETACH PARTITION](https://www.postgresql.org/docs/current/sql-altertable.html)
- [PostgreSQL: BRIN indexes](https://www.postgresql.org/docs/current/brin.html)
- [pg_partman](https://github.com/pgpartman/pg_partman)

Back to [the lesson](README.md).
