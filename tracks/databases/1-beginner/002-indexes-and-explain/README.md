# 002 · Indexes and EXPLAIN

> Track: `databases` · Level: beginner · Time: ~30 min

## Why it matters (2 min)
Most "the app is slow" incidents are one missing or wrong index. Reading a query plan is the skill that turns *"the database is slow"* into *"this query scans 300k rows because the index column order is wrong."* AI can suggest indexes, but whether one fits depends on your real queries, data distribution and write load, and judging that is your job.

## Core concepts (8–10 min)

**What an index is.** A B-tree: a sorted copy of one or more columns, with pointers back to the rows. Lookups take O(log n) instead of reading every row. The cost is that every `INSERT`/`UPDATE` must also update every index.

**EXPLAIN** shows the plan Postgres picked. `EXPLAIN ANALYZE` actually runs the query and shows real timings:

```sql
EXPLAIN ANALYZE SELECT * FROM events WHERE user_id = 42;
--  Seq Scan on events  (cost=0.00..7134.00 rows=30 ...) (actual time=0.03..28.1 rows=31 ...)
--    Filter: (user_id = 42)
--    Rows Removed by Filter: 299969          <- read 300k rows to find 31
```

| Plan node | Meaning |
|---|---|
| `Seq Scan` | read the whole table |
| `Index Scan` | walk the index, fetch matching rows |
| `Index Only Scan` | the index alone has every needed column |
| `Bitmap Index Scan` + `Bitmap Heap Scan` | collect many matches from the index, then read them in disk order |

**Composite indexes and column order.** An index on `(a, b)` is sorted by `a`, then `b` within each `a`. It helps `WHERE a = ?`, `WHERE a = ? AND b > ?` and `WHERE a = ? ORDER BY b`, but **not** `WHERE b = ?` alone. Rule of thumb: **equality columns first, then the range or sort column.**

**Expression indexes.** `WHERE payload ->> 'country' = 'NZ'` can't use an index on `payload`; it needs an index on the *exact expression* `((payload ->> 'country'))`. The same applies to `lower(email)`.

**Selectivity.** Indexes win when the query returns a small fraction of rows. For `WHERE kind = 'page_view'` (70% of rows) a seq scan is genuinely faster, and Postgres will rightly ignore your index.

## Hands-on (10–15 min)
`setup.sql` loads 300k rows into `events`. Make these three queries use an index, with **at most 3 indexes**, in `exercise/indexes.sql`:

```sql
-- Q1: a user's latest activity
SELECT * FROM events WHERE user_id = 42 ORDER BY created_at DESC LIMIT 20;
-- Q2: purchases in the last day
SELECT count(*) FROM events WHERE kind = 'purchase' AND created_at >= now() - interval '1 day';
-- Q3: events from a rare country
SELECT * FROM events WHERE payload ->> 'country' = 'NZ';
```

Explore first: load the data, then run `EXPLAIN ANALYZE` on each query before and after adding an index:

```bash
cd tracks/databases
./check.sh 1-beginner/002-indexes-and-explain          # fails at first, but leaves the data loaded
docker compose exec db psql -U learn -d learn -c "SET search_path TO lesson; EXPLAIN ANALYZE SELECT * FROM events WHERE user_id = 42 ORDER BY created_at DESC LIMIT 20;"
```

Done = `./check.sh 1-beginner/002-indexes-and-explain` prints `PASS`.

## Check yourself
1. You have an index on `(created_at, user_id)`. Does it help Q1? Why or why not?
2. Why might Postgres choose a Seq Scan even though a matching index exists?
3. Why not just index every column?

<details>
<summary>Answers</summary>

1. Barely. `user_id` isn't the leading column, so Postgres can't jump to user 42's rows; it would have to walk the whole index. Equality column first: `(user_id, created_at)`.
2. Low selectivity (the query returns a large share of the table), a tiny table, or stale statistics (run `ANALYZE`). The planner picks whatever it estimates is cheapest.
3. Every index slows down writes, uses disk and memory, and adds vacuum work. Index for your real query patterns, and drop indexes nobody uses (`pg_stat_user_indexes.idx_scan = 0`).

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (what an index is, reading EXPLAIN, composite indexes, expression and partial indexes, selectivity and statistics), each with a drill
- [Use The Index, Luke](https://use-the-index-luke.com/), the best free guide to SQL indexing
- [PostgreSQL: using EXPLAIN](https://www.postgresql.org/docs/current/using-explain.html)

## Next
→ [003 · Joins and aggregations](../003-joins-and-aggregations/)
