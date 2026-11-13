# 010 · Partitioning

> Track: `databases` · Level: advanced · Time: ~25 min

## Why it matters (2 min)
Some tables grow forever: events, logs, measurements. At a few billion rows, deleting old data becomes a multi-hour `DELETE` that bloats the table, and every index gets huge. Partitioning turns "delete last year" into dropping a table in milliseconds, and lets queries skip whole months. It also adds complexity and can make queries *slower*. Deciding whether a table should be partitioned, and by which key, is a design call that's expensive to undo.

## Core concepts (8–10 min)

**Declarative partitioning.** One parent table, no rows of its own, and child tables that each hold a range:

```
measurements  (PARTITION BY RANGE (recorded_at))
 ├─ measurements_2025_01   FROM ('2025-01-01') TO ('2025-02-01')   <- upper bound exclusive
 ├─ measurements_2025_02   FROM ('2025-02-01') TO ('2025-03-01')
 ├─ measurements_2025_03   ...
 └─ measurements_default   DEFAULT (everything else)
```

You query and insert through the parent; Postgres routes rows. Other strategies: `LIST` (e.g. by region) and `HASH` (spread evenly).

**Partition pruning** is the whole point for reads: with `WHERE recorded_at >= '2025-02-01' AND recorded_at < '2025-03-01'`, the plan only contains `measurements_2025_02`. It only works when the query filters on the **partition key itself**. `WHERE date_trunc('month', recorded_at) = ...` or a query by `device_id` alone scans *every* partition, and that is slower than one big table.

**Retention becomes cheap:**

```sql
ALTER TABLE measurements DETACH PARTITION measurements_2024_01 CONCURRENTLY;  -- PG14+
DROP TABLE measurements_2024_01;   -- instant; no DELETE, no bloat, no vacuum debt
```

**Rules and gotchas:**
- Primary keys / unique constraints must **include the partition key** (each partition only checks its own rows).
- Indexes created on the parent are created on every partition, including future ones.
- Partitions must exist *before* data arrives. Create them ahead of time (cron, `pg_partman`). Without a default partition the INSERT fails; with one, the data piles up in the default and creating the proper partition later fails until you move it out.
- Aim for partitions in the millions-to-hundreds-of-millions of rows, not thousands of tiny ones: planning time grows with the number of partitions.

**When not to partition:** the table is under ~100 GB, queries don't filter on a natural key like time, or you just want faster queries (an index usually does more).

## Hands-on (10–15 min)
In `exercise/partitioning.sql` create:

- `measurements(device_id integer, recorded_at timestamptz, value double precision)`, all `NOT NULL`, `PRIMARY KEY (device_id, recorded_at)`, `PARTITION BY RANGE (recorded_at)`
- partitions `measurements_2025_01`, `measurements_2025_02`, `measurements_2025_03` (calendar months, UTC) and `measurements_default`
- `create_month_partition(p_month date) RETURNS text`: creates `measurements_YYYY_MM` for the month containing `p_month` if it doesn't exist, returns its name

```bash
cd tracks/databases
./check.sh 3-advanced/010-partitioning
```

Done = `PASS`. The check loads 21,601 readings, checks where they landed, checks that a February query is pruned to one partition, and creates April with your function. Then look at pruning yourself:

```bash
docker compose exec db psql -U learn -d learn -c "SET search_path TO lesson; EXPLAIN SELECT count(*) FROM measurements WHERE recorded_at >= '2025-02-10' AND recorded_at < '2025-02-11';"
docker compose exec db psql -U learn -d learn -c "SET search_path TO lesson; EXPLAIN SELECT count(*) FROM measurements WHERE device_id = 3;"
```

## Check yourself
1. Why must the primary key include `recorded_at`?
2. Most queries are "all readings for device X in the last 24 hours". Is partitioning by month a good fit? What about a query "all readings for device X, ever"?
3. Why is `DROP TABLE` of an old partition better than `DELETE FROM measurements WHERE recorded_at < ...`?

<details>
<summary>Answers</summary>

1. Uniqueness is enforced by each partition's own index. Two rows with the same `device_id` but in different partitions could never be compared, so Postgres only allows unique keys that contain the partition key, which guarantees duplicates land in the same partition.
2. The 24-hour query is a great fit: it's pruned to one or two partitions, and the `(device_id, recorded_at)` index in each is small. "Ever" can't be pruned, so it visits every partition's index, which is fine for a few dozen partitions and a real cost for thousands.
3. `DELETE` writes a dead tuple and WAL for every row, then vacuum has to clean up, and the space is reused but rarely returned. `DROP TABLE` removes the files: instant, almost no WAL, no bloat.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (declarative partitioning, partition pruning, retention with detach and drop, keys and indexes, creating partitions ahead and the default partition, when not to partition), each with a drill
- [PostgreSQL: table partitioning](https://www.postgresql.org/docs/current/ddl-partitioning.html)
- [pg_partman: automated partition maintenance](https://github.com/pgpartman/pg_partman)

## Next
→ [011 · MVCC and WAL internals](../011-mvcc-and-wal-internals/)
