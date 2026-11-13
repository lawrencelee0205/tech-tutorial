# 008 · Deep dive: Query tuning

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small extension of `exercise/tuning.sql`. `./check.sh 2-intermediate/008-query-tuning` must still print `PASS`, and most drills add a few assertions in a scratch file `drill.sql` that you run right after the check.

How to run a drill (from `tracks/databases`, Postgres 17 as in the track README):

```bash
./check.sh 2-intermediate/008-query-tuning \
  && docker compose exec -T db psql -U learn -d learn -v ON_ERROR_STOP=1 < drill.sql
```

`check.sh` leaves the `lesson` schema loaded, so start `drill.sql` with `SET search_path TO lesson;`. After the check, `customers` and `orders` are loaded and analyzed, your views and indexes exist, and so does the check's helper `plan_of(query text) RETURNS text`, which returns `EXPLAIN (FORMAT JSON)` output as text. Drill assertions use the same style as `check.sql`: a `DO` block that raises `FAIL: ...`. Keep `drill.sql` out of git.

Contents:
1. [Reading EXPLAIN (ANALYZE, BUFFERS)](#1-reading-explain-analyze-buffers)
2. [Statistics and row estimates](#2-statistics-and-row-estimates)
3. [Sargable predicates](#3-sargable-predicates)
4. [NOT IN, NOT EXISTS and anti joins](#4-not-in-not-exists-and-anti-joins)
5. [Keyset pagination](#5-keyset-pagination)
6. [The tuning loop](#6-the-tuning-loop)

---

## 1. Reading EXPLAIN (ANALYZE, BUFFERS)

### What each option does
- `EXPLAIN q` shows the plan the planner chose and its *estimates*. It doesn't run `q`.
- `EXPLAIN (ANALYZE) q` **runs** `q` and adds what really happened. For `INSERT`, `UPDATE` or `DELETE`, wrap it: `BEGIN; EXPLAIN (ANALYZE) ...; ROLLBACK;`.
- `BUFFERS` adds how many 8 kB pages each node touched. Postgres 18 includes it automatically with `ANALYZE`.
- Others worth knowing: `SETTINGS` (non-default planner settings), `WAL` (WAL generated, Postgres 13+), `FORMAT JSON` (for scripts, as `check.sql` does), and `TIMING OFF` when per-node timing overhead distorts a query with millions of rows.

### Anatomy of one node
```
Index Scan using orders_created_id_idx on orders  (cost=0.42..41.20 rows=540 width=24)
                                                   (actual time=0.020..0.310 rows=548 loops=1)
  Index Cond: ((created_at >= '...') AND (created_at < '...'))
  Buffers: shared hit=553
```

| Field | Meaning |
|---|---|
| `cost=0.42..41.20` | estimated cost to the first row .. to the last row, in arbitrary units (`seq_page_cost` = 1) |
| `rows=540` | estimated rows this node returns, **per loop** |
| `width=24` | estimated average row size in bytes |
| `actual time=0.020..0.310` | real ms to the first row .. last row, **per loop** |
| `rows=548` | real rows returned, **per loop** (Postgres 18 prints it with two decimals) |
| `loops=1` | how many times the node ran; inner sides of nested loops run once per outer row |
| `Buffers: shared hit=553` | pages found in shared buffers; `read=` came from the OS or disk |

A node's numbers *include its children*. To find where time goes, subtract a child's total from its parent's. For a node with `loops=1000` and `actual time=..0.05`, the total is about 50 ms.

### Lines that point at a problem
- `Rows Removed by Filter: 199452`: rows read and thrown away. A filter on an index scan means the index matched only part of the `WHERE`.
- `Heap Fetches: 9000` on an `Index Only Scan`: the visibility map isn't up to date, so it isn't really index-only. Vacuum the table.
- `Sort Method: external merge  Disk: 23456kB`: the sort didn't fit in `work_mem` and spilled to disk. `top-N heapsort` means `ORDER BY ... LIMIT` kept only the top rows, which is cheap.
- `Batches: 8` on a `Hash` node: the hash table didn't fit in memory either.
- `Heap Blocks: exact=... lossy=...` on a `Bitmap Heap Scan`: lossy blocks mean the bitmap was too big for `work_mem`, and every row on those pages has to be rechecked.
- `Buffers: ... read=` much bigger than `hit=`: cold cache. Run it twice before judging; the first run of anything is slower.

### Gotchas
- `EXPLAIN ANALYZE` time doesn't include sending rows to the client. A query that returns 1M rows can look fast here and be slow in the app. Postgres 17 adds `SERIALIZE` to measure converting the output.
- `Planning Time` matters for very short queries and for tables with many partitions.

**Drill:** add a function `estimate_error(p_query text) RETURNS numeric` to `exercise/tuning.sql` that runs `EXPLAIN (ANALYZE, FORMAT JSON)` on `p_query` and returns the top node's `"Actual Rows"` divided by its `"Plan Rows"` (read them with `plan->0->'Plan'->>'Actual Rows'`). In `drill.sql`, raise `FAIL` unless `estimate_error('SELECT * FROM orders_on_day')` is between 0.5 and 2. Then call it with the original expression version, `'SELECT * FROM orders WHERE (created_at AT TIME ZONE ''UTC'')::date = ''2024-03-01'''`, and print the ratio with `RAISE NOTICE`. That estimate is a fixed default guess, not a measurement; section 2 explains where it comes from.

---

## 2. Statistics and row estimates

### Where estimates come from
`ANALYZE` (also run by autovacuum) samples up to `300 × default_statistics_target` rows per table (30,000 with the default of 100) and stores, per column, what you can read in `pg_stats`:

| Column | Meaning |
|---|---|
| `null_frac` | fraction of NULLs |
| `n_distinct` | number of distinct values; negative means "this fraction of the row count" (−1 = unique) |
| `most_common_vals`, `most_common_freqs` | the most frequent values and how often each appears |
| `histogram_bounds` | values splitting the rest into equal-sized buckets, for range estimates |
| `correlation` | how well the physical row order matches the column's sort order (1 = perfectly, helps index range scans) |

```sql
SELECT attname, null_frac, n_distinct, correlation
FROM pg_stats WHERE schemaname = 'lesson' AND tablename = 'orders';
```

### Where estimates go wrong
- **Expressions.** For `(created_at AT TIME ZONE 'UTC')::date = '2024-03-01'` there are no stats about the expression, so the planner falls back to a fixed default selectivity. An expression index gets its own statistics on the next `ANALYZE` (they show up in `pg_stats` under the index's name). So does `CREATE STATISTICS` on an expression (Postgres 14+).
- **Correlated columns.** The planner assumes conditions are independent: `city = 'Paris' AND country = 'France'` is estimated as the product of both selectivities, far too low. Fix with extended statistics:

  ```sql
  CREATE STATISTICS addr_stats (dependencies, ndistinct, mcv) ON city, country FROM addresses;
  ANALYZE addresses;
  ```
- **Stale stats.** After a bulk load, run `ANALYZE` yourself instead of waiting for autovacuum. `check.sql` starts with `ANALYZE` for this reason.
- **Skewed data.** If a few values dominate and 100 MCVs don't capture them, raise the target for that column: `ALTER TABLE orders ALTER COLUMN customer_id SET STATISTICS 1000;` then `ANALYZE`.

### Why an estimate matters
The planner picks join methods and scan types from row counts. Estimating 5 rows when there are 90,000 often produces a nested loop that runs its inner side 90,000 times. Fix the estimate, and the plan usually fixes itself. Forcing plans with `SET enable_nestloop = off` is a diagnostic tool, not a fix.

**Drill:** in `drill.sql`, assert from `pg_stats` that `orders.customer_id` has a `null_frac` between 0.005 and 0.02 (the ~1% guest orders) and an `n_distinct` between 6,000 and 10,000 (customers 1 to 8000 order). Then compare the planner's view of Q1's original expression with the rewrite: use `plan_of(...)`, cast it to `json`, and read `->0->'Plan'->>'Plan Rows'` for both. `RAISE NOTICE` both estimates next to the real count (about 550 rows).

---

## 3. Sargable predicates

### The rule
A B-tree index on `x` can serve `x <op> constant` where `<op>` is one of the operators in the index's operator class (`<`, `<=`, `=`, `>=`, `>`, plus `IN`/`= ANY`, `IS NULL`, and row comparisons). The column must appear bare. Anything that transforms the column per row (a function, a cast, arithmetic) hides it.

| Not sargable | Sargable rewrite |
|---|---|
| `date(created_at) = '2024-03-01'` | `created_at >= '2024-03-01' AND created_at < '2024-03-02'` |
| `created_at + interval '1 day' > now()` | `created_at > now() - interval '1 day'` |
| `lower(email) = 'a@b.com'` | an expression index on `lower(email)`, or a normalized column (lesson 007) |
| `int_col = 42.0` | `int_col = 42` |
| `name LIKE '%son'` | no B-tree helps; use `pg_trgm` with a GIN index |
| `name LIKE 'Sm%'` | works only with a `C` collation or a `text_pattern_ops` index |

### Expression indexes
When you can't change the query, index the expression exactly as written:

```sql
CREATE INDEX ON users (lower(email));
-- used by:     WHERE lower(email) = 'ada@example.com'
-- not used by: WHERE email = 'ada@example.com'
```

The function must be `IMMUTABLE`. `date_trunc('day', ts)` on a `timestamptz` is only `STABLE` (it depends on the `TimeZone` setting), so it can't be indexed; `(ts AT TIME ZONE 'UTC')` with a constant zone can.

### Type mismatches
`id = 42.0` compares `bigint` with `numeric`. There's no `bigint = numeric` operator in the B-tree's operator family, so Postgres casts the *column* to `numeric` for each row. Integer types mix freely (`bigint = integer` is fine), and so do `date` and `timestamptz`. The usual source is an application driver sending a parameter with the wrong type.

### Time zones in literals
`created_at >= '2024-03-01'` is sargable, but the literal is read in the session's `TimeZone`. The same query returns different rows for a session in UTC and one in `America/New_York`. Write the zone in the literal (`'2024-03-01 00:00+00'`), or pass a `timestamptz` from the app.

### OR across columns
`WHERE a = 1 OR b = 2` can use two indexes combined with a `BitmapOr`, but only if *both* sides are indexed. Otherwise it's a seq scan. Rewriting as `UNION` (or `UNION ALL` with care for duplicates) lets each half use its own index.

**Drill:** in `drill.sql`, assert with `plan_of` that `SELECT * FROM orders WHERE id = 42` contains `"Index Cond"` and that `SELECT * FROM orders WHERE id = 42.0` does not. Then show the time zone trap: in one `DO` block, `SET LOCAL timezone = 'America/New_York';` and count `orders` where `created_at >= '2024-03-01' AND created_at < '2024-03-02'` (no zone in the literals). Raise `FAIL` if that count *equals* `(SELECT count(*) FROM orders_on_day)`, because it shouldn't.

---

## 4. NOT IN, NOT EXISTS and anti joins

### Three-valued logic
`x NOT IN (a, b, c)` means `x <> a AND x <> b AND x <> c`. If any of them is NULL, that comparison is NULL, so the result is either false or NULL, never true. `WHERE` keeps only true rows. One NULL in the subquery and the query returns nothing.

`IN` doesn't have this problem in a `WHERE`: `x IN (1, NULL)` is true when `x = 1` and NULL (filtered out, same as false) otherwise.

### How each form is planned

| Form | Plan |
|---|---|
| `WHERE NOT EXISTS (SELECT 1 FROM o WHERE o.k = c.k)` | anti join: `Hash Anti Join`, `Merge Anti Join` or `Nested Loop Anti Join`; Postgres 16+ can also use `Hash Right Anti Join` |
| `LEFT JOIN o ON o.k = c.k WHERE o.k IS NULL` | anti join too, same result as `NOT EXISTS` |
| `WHERE k NOT IN (SELECT ...)` | a `Filter` with a SubPlan: hashed if the subquery result fits in `work_mem`, otherwise the subquery is re-scanned for **every outer row** |
| `WHERE EXISTS (...)` or `k IN (SELECT ...)` | semi join (or a join on a de-duplicated inner side) |

The last-resort `NOT IN` plan is why some queries are fine in development and then take hours after the table grows past `work_mem`.

### Writing NOT EXISTS
```sql
SELECT c.id, c.name
FROM customers c
WHERE NOT EXISTS (
    SELECT 1 FROM orders o
    WHERE o.customer_id = c.id     -- correlated: the anti join's join condition
);
```

The `SELECT 1` list doesn't matter; only whether a row exists. A missing correlation (`WHERE o.customer_id = id` where `id` resolves to `o.id`) is a classic bug: qualify every column.

### If you must keep NOT IN
Add `WHERE customer_id IS NOT NULL` to the subquery. The result becomes correct, but the plan is still a SubPlan filter, not an anti join.

**Drill:** in `drill.sql`, prove three formulations equal. Count customers without orders using (a) your view `customers_without_orders`, (b) a `LEFT JOIN orders ... WHERE o.id IS NULL`, and (c) `NOT IN` with `WHERE customer_id IS NOT NULL` added to the subquery. Raise `FAIL` unless all three counts match and equal 2000 (customers 8001 to 10000). Then use `plan_of` to assert that (b)'s plan contains `Anti` and (c)'s does not.

---

## 5. Keyset pagination

### Why OFFSET is slow and wrong
`ORDER BY created_at DESC LIMIT 50 OFFSET 100000` must produce and discard 100,000 rows to return 50. Cost grows with the page number. And if a row is inserted at the top between page loads, every row shifts down by one, so the next page repeats a row. A deletion skips one.

### The keyset idea
Remember the sort key of the last row shown, and ask for rows strictly after it:

```sql
SELECT id, created_at FROM orders
WHERE (created_at, id) < ($1, $2)          -- the cursor: last row of the previous page
ORDER BY created_at DESC, id DESC
LIMIT 50;
```

- The sort key must be **unique**, so add the primary key as a tie-breaker.
- **Row comparison** `(a, b) < (x, y)` means `a < x OR (a = x AND b < y)`. Postgres can use it directly as one B-tree `Index Cond` on an index on `(a, b)`, and start reading at the cursor. The spelled-out `OR` form returns the same rows but usually can't start at the cursor.
- **Directions must match the index.** An index on `(created_at, id)` serves `ORDER BY created_at DESC, id DESC` by scanning backwards. A mixed order like `created_at DESC, id ASC` needs an index declared `(created_at DESC, id ASC)` and can't use a single row comparison, since the comparison would have to go one way on one column and the other way on the next.
- **NULLs break it.** A comparison with NULL is NULL. Keep sort-key columns `NOT NULL`, or use `COALESCE` consistently in both the index and the query.

### Previous page
Flip the comparison and the order, then flip the result back:

```sql
SELECT * FROM (
    SELECT id, created_at FROM orders
    WHERE (created_at, id) > ($1, $2)     -- first row of the current page
    ORDER BY created_at, id
    LIMIT 50
) page
ORDER BY created_at DESC, id DESC;
```

### API design
- Encode the cursor as an opaque token (base64 of the key values) so clients can't depend on its contents.
- You can't jump to "page 37". For a UI that needs that, keyset is the wrong tool; for feeds, exports and infinite scroll it's the right one.
- Don't run `count(*)` on every page request just to show a total.

**Drill:** add a view `orders_prev_page` to `exercise/tuning.sql`: the 50 orders just *newer* than the same cursor `(2024-06-01 00:00 UTC, id 100000)`, returned newest first, built like the "previous page" query above. In `drill.sql` assert that it returns 50 rows, that none of them is at or before the cursor (`(created_at, id) <= (...)`), and that its plan from `plan_of` contains `"Index Cond"`. Its plan will contain one small `Sort` for the outer reorder; that's expected.

---

## 6. The tuning loop

### 1. Find the queries worth tuning
Tune by total cost, not by the slowest single run. A 2 ms query called 50,000 times a minute costs more than a 3 s report run hourly. `pg_stat_statements` normalizes queries (constants become `$1`) and keeps totals:

```sql
SELECT calls, round(total_exec_time) AS total_ms, round(mean_exec_time, 2) AS mean_ms,
       rows, shared_blks_hit + shared_blks_read AS blocks, left(query, 80) AS query
FROM pg_stat_statements
ORDER BY total_exec_time DESC
LIMIT 10;
```

It must be in `shared_preload_libraries` (a server restart) and then `CREATE EXTENSION pg_stat_statements`. The lesson container doesn't load it. To try it, add `command: postgres -c shared_preload_libraries=pg_stat_statements` to `docker-compose.yml` and `docker compose up -d`. The columns are `total_exec_time` and `mean_exec_time` since Postgres 13 (before that, `total_time`).

For catching slow plans in production, `auto_explain` logs the plan of every query slower than `auto_explain.log_min_duration`.

### 2. Reproduce the real query
- **Use real parameter values.** The plan for a rare value can differ from the plan for a common one.
- **Prepared statements** use a generic plan after five executions if it doesn't look worse than the custom ones. A query that's fast with literals in psql can be slow in the app for this reason. `EXPLAIN (GENERIC_PLAN)` (Postgres 16+) shows the generic plan; `plan_cache_mode` (Postgres 12+) controls the choice.
- **Use production-like data volumes.** Plans on 1,000 rows tell you little about 100 million.

### 3. Change one thing, then check both speed and result
Compare buffers, not just time: the total of `hit` plus `read` doesn't depend on cache warmth or machine load (only the split between them does). And prove the result didn't change. For two queries `a` and `b`, this returns no rows only if they produce the same multiset of rows:

```sql
(SELECT * FROM a EXCEPT ALL SELECT * FROM b)
UNION ALL
(SELECT * FROM b EXCEPT ALL SELECT * FROM a);
```

Order matters for paginated queries, so compare arrays built with `array_agg(id ORDER BY ...)`, as `check.sql` does.

### 4. Keep it fixed
Add the query and its expected plan shape to a test (like `check.sql`), or at least record the before/after numbers in the pull request.

**Drill:** add a function `buffers_used(p_query text) RETURNS bigint` to `exercise/tuning.sql` that runs `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)` and returns `"Shared Hit Blocks"` plus `"Shared Read Blocks"` of the top node (`plan->0->'Plan'`). Top-node counts include all children. In `drill.sql`, compare `buffers_used('SELECT * FROM orders_next_page')` with the OFFSET version, `'SELECT id, customer_id, created_at, total_cents FROM orders ORDER BY created_at DESC, id DESC OFFSET 100000 LIMIT 50'`. Raise `FAIL` unless the OFFSET version uses at least 10 times as many buffers, and `RAISE NOTICE` both numbers.

---

## Further reading
- [PostgreSQL: using EXPLAIN](https://www.postgresql.org/docs/current/using-explain.html)
- [PostgreSQL: statistics used by the planner](https://www.postgresql.org/docs/current/planner-stats.html)
- [PostgreSQL: CREATE STATISTICS](https://www.postgresql.org/docs/current/sql-createstatistics.html)
- [PostgreSQL: row constructor comparison](https://www.postgresql.org/docs/current/functions-comparisons.html#ROW-WISE-COMPARISON)
- [PostgreSQL: pg_stat_statements](https://www.postgresql.org/docs/current/pgstatstatements.html) and [auto_explain](https://www.postgresql.org/docs/current/auto-explain.html)
- [Use The Index, Luke](https://use-the-index-luke.com/)

Back to [the lesson](README.md).
