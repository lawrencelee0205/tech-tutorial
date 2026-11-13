# 002 · Deep dive: Indexes and EXPLAIN

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small extension of `exercise/indexes.sql` or an experiment on the loaded data. `./check.sh 1-beginner/002-indexes-and-explain` must still print `PASS` (still at most 3 indexes), and most drills add assertions in a scratch file `drill.sql` that you run right after the check.

How to run a drill (from `tracks/databases`, Postgres 17 as in the track README):

```bash
./check.sh 1-beginner/002-indexes-and-explain \
  && docker compose exec -T db psql -U learn -d learn -v ON_ERROR_STOP=1 < drill.sql
```

`check.sh` leaves the `lesson` schema loaded (300k events, your indexes, fresh statistics from `ANALYZE`), so start `drill.sql` with `SET search_path TO lesson;`. Assertions use the same style as `check.sql`: a `DO` block that runs `EXPLAIN (FORMAT JSON)` into a `json` variable and raises `FAIL: ...`. Keep `drill.sql` out of git.

Contents:
1. [What an index is](#1-what-an-index-is)
2. [Reading EXPLAIN](#2-reading-explain)
3. [Composite indexes and column order](#3-composite-indexes-and-column-order)
4. [Expression and partial indexes](#4-expression-and-partial-indexes)
5. [Selectivity and planner statistics](#5-selectivity-and-planner-statistics)

---

## 1. What an index is

### Heap and index
A Postgres table is a **heap**: rows sit in 8 kB pages in no particular order. Each row version has a physical address, its TID `(page, slot)`. A B-tree index stores `(key, TID)` entries sorted by key in a balanced tree of pages, so a lookup touches a handful of pages (root, inner, leaf) and then fetches the row from the heap.

Two consequences:
- An **Index Scan** costs two kinds of reads: index pages, then heap pages. Fetching 10,000 rows scattered over the table can cost more random reads than a sequential scan.
- An **Index Only Scan** skips the heap, but only for pages the **visibility map** marks all-visible (set by `VACUUM`). Otherwise Postgres must still check the heap, which `EXPLAIN ANALYZE` shows as `Heap Fetches`.

### Index types

| Type | Good for | Example |
|---|---|---|
| B-tree (default) | `=`, `<`, `>`, `BETWEEN`, `ORDER BY`, prefix `LIKE 'abc%'` (with `C` collation or `text_pattern_ops`) | `(user_id, created_at)` |
| Hash | `=` only | rarely better than B-tree |
| GIN | "contains" on composite values: `jsonb`, arrays, full-text | `USING gin (payload jsonb_path_ops)` |
| GiST | ranges, geometry, nearest-neighbour, exclusion constraints | lesson 004's bookings |
| BRIN | huge tables where the column follows physical order (append-only timestamps) | `USING brin (created_at)` |

### The write cost
Each `INSERT` adds an entry to every index. An `UPDATE` normally creates a new row version and new entries in every index, unless it is a **HOT** (heap-only tuple) update: no indexed column changed and the new version fits on the same page. Every extra index on a column you update turns HOT updates into full ones. After the exercise every column of `events` is in some index (`id` in the primary key, `payload` through the expression index), so every update that changes a value in `events` is a full, non-HOT update.

### Deduplication
Since Postgres 13, B-tree leaf pages store a repeated key once with a list of TIDs. Indexes on low-cardinality columns (`user_id` with 30 rows each, `kind` with 4 values) shrink a lot.

### Creating indexes in production
Plain `CREATE INDEX` blocks writes to the table for the whole build. `CREATE INDEX CONCURRENTLY` doesn't, but it is slower, can't run inside a transaction block, and if it fails it leaves an `INVALID` index you must drop. Lesson 007 covers it.

**Drill:** prove a single-column index on the leading column of your Q1 index is redundant. In `drill.sql`: create `events_user_only_idx ON events (user_id)`, assert with `pg_relation_size()` that it is smaller than your Q1 index (deduplication plus a narrower key), then drop it and assert that `EXPLAIN (FORMAT JSON) SELECT count(*) FROM events WHERE user_id = 42` still contains `Index` (your composite serves it). A redundant index costs writes and buys nothing.

---

## 2. Reading EXPLAIN

### The fields
```
Limit  (cost=0.42..80.81 rows=20 width=72) (actual time=0.031..0.074 rows=20 loops=1)
  ->  Index Scan using events_user_created_idx on events  (cost=0.42..121.02 rows=30 width=72) (actual ...)
        Index Cond: (user_id = 42)
```
(Numbers are illustrative.)

| Field | Meaning |
|---|---|
| `cost=A..B` | planner estimate in abstract units: A = startup cost before the first row, B = total cost to return all rows |
| `rows` | estimated rows this node returns |
| `width` | estimated average row size in bytes |
| `actual time=A..B` | milliseconds to first row and to last row, **per loop** |
| `rows` (actual) | rows returned, **per loop** (averaged) |
| `loops` | how many times the node ran; multiply time and rows by it for the total |

Read the tree from the innermost node outwards; each `->` feeds its parent. A `Limit` can stop its child early, which is why the child's estimated total cost is higher than the `Limit`'s.

### Where cost numbers come from
Costs are weighted page reads and CPU work. The defaults: `seq_page_cost = 1.0`, `random_page_cost = 4.0`, `cpu_tuple_cost = 0.01`, `cpu_index_tuple_cost = 0.005`, `cpu_operator_cost = 0.0025`. A sequential scan with one filter costs roughly `pages × 1.0 + rows × (0.01 + 0.0025)`. On SSDs many teams lower `random_page_cost` to about 1.1, which makes index scans look cheaper. Costs only matter relative to each other within one plan choice.

### Options worth knowing

| Option | Shows |
|---|---|
| `ANALYZE` | actually runs the query: real times and row counts |
| `BUFFERS` | pages found in shared buffers (`shared hit`) vs read from the OS or disk (`read`); on by default with `ANALYZE` from **Postgres 18** |
| `VERBOSE` | output columns, schema-qualified names |
| `SETTINGS` | non-default planner settings in effect |
| `FORMAT JSON` | machine-readable plan, as used by `check.sql` |
| `SERIALIZE`, `MEMORY` | cost of converting output rows, planner memory (**Postgres 17+**) |

### The first thing to look for
**Estimated rows vs actual rows.** A node that expects 30 rows and gets 30,000 means the planner chose its plan on wrong information, and everything above it (join method, join order) may be wrong too. Fix statistics before fixing the query (section 5).

Then: `Rows Removed by Filter` (rows read and thrown away), `Sort Method: external merge  Disk: ...` (sort spilled past `work_mem`), and high `read` counts under `BUFFERS`.

### Gotchas
- `EXPLAIN ANALYZE` **executes** the statement. For `UPDATE`/`DELETE`, wrap it: `BEGIN; EXPLAIN ANALYZE ...; ROLLBACK;`
- The first run reads from disk, later runs from cache. Compare runs at the same cache temperature, and use `BUFFERS` to see which you got.
- Timing overhead on queries with millions of tiny node calls can be large; `EXPLAIN (ANALYZE, TIMING off)` keeps the row counts but drops per-node timing.

**Drill:** Q1 is fast partly because the index returns rows already sorted. In `drill.sql`, assert that Q1's plan has no sort step:

```sql
DO $$
DECLARE plan json;
BEGIN
    EXECUTE 'EXPLAIN (FORMAT JSON) SELECT * FROM events WHERE user_id = 42 ORDER BY created_at DESC LIMIT 20'
        INTO plan;
    IF plan::text LIKE '%"Node Type": "Sort"%' THEN
        RAISE EXCEPTION 'FAIL: Q1 still sorts: %', plan;
    END IF;
END $$;
```

Then change your Q1 index to `(user_id)` only and rerun: the check still passes, but the drill fails, because Postgres now fetches all of user 42's rows and sorts them. Put the composite back. Finally run `EXPLAIN (ANALYZE, BUFFERS)` on Q1 in psql and find `shared hit` and `read`.

---

## 3. Composite indexes and column order

### Think of a phone book
An index on `(user_id, created_at DESC)` is sorted by `user_id`, and inside each user by `created_at` newest first. Postgres can jump to user 42 and read their newest 20 entries in order. Which queries can use it efficiently:

| Query shape | Efficient? |
|---|---|
| `WHERE user_id = 42` | yes |
| `WHERE user_id = 42 AND created_at > ...` | yes: one contiguous range |
| `WHERE user_id = 42 ORDER BY created_at DESC LIMIT 20` | yes: no sort, stops after 20 |
| `WHERE user_id IN (1, 2, 3)` | yes: one range per value |
| `WHERE created_at > ...` (no `user_id`) | no on Postgres 17 (it would read the whole index) |
| `WHERE user_id > 40 AND created_at > ...` | only the `user_id` part narrows the range; `created_at` is checked entry by entry |

Rule: **equality columns first, then one range or sort column.** After the first range condition, later columns can't narrow the scan.

**Postgres 18** adds B-tree *skip scan*: with few distinct values in the leading column, it can use `(kind, created_at)` for `WHERE created_at > ...` by probing each `kind`. Don't design around it on 17.

### Sort direction
A B-tree can be read backwards, so for a single sort column `ASC` vs `DESC` in the index doesn't matter: `(user_id, created_at)` also serves `ORDER BY created_at DESC` (you'll see `Index Scan Backward`). Direction matters when sorting by **two** columns in opposite directions: `ORDER BY a ASC, b DESC` needs an index on `(a, b DESC)` or `(a DESC, b)`. `NULLS FIRST/LAST` must match too.

### Covering indexes with `INCLUDE`
Since Postgres 11, `INCLUDE` adds payload columns to the leaf entries. They aren't part of the sort key and can't be searched, but they let a query be answered by an **Index Only Scan**:

```sql
CREATE INDEX ON events (user_id, created_at DESC) INCLUDE (kind);
-- SELECT created_at, kind FROM events WHERE user_id = 42 ORDER BY created_at DESC LIMIT 20
-- can now skip the heap for all-visible pages
```

Don't `INCLUDE` wide columns like `payload`: the index balloons, and you've built a second copy of the table.

### One index for several queries
Before adding an index, check whether an existing one already has your columns as a prefix. `(kind, created_at)` serves `WHERE kind = 'purchase'` too. Fewer, well-ordered composites beat many single-column indexes. Postgres *can* combine single-column indexes with a `BitmapAnd`, but that is usually slower than one good composite.

**Drill:** add `INCLUDE (kind)` to your Q1 index in `exercise/indexes.sql` (still 3 indexes; the check still passes). In `drill.sql`, run `VACUUM events;` (it sets the visibility map; it can't run inside a `DO` block), then assert that `EXPLAIN (FORMAT JSON) SELECT created_at, kind FROM events WHERE user_id = 42 ORDER BY created_at DESC LIMIT 20` contains `Index Only Scan`. Then run that query with `EXPLAIN ANALYZE` in psql and find `Heap Fetches: 0`.

---

## 4. Expression and partial indexes

### Expression indexes must match exactly
The planner matches the query's expression against the index's expression structurally. An index on `((payload ->> 'country'))` serves `payload ->> 'country' = 'NZ'`, but not `payload -> 'country' = '"NZ"'` and not `lower(payload ->> 'country') = 'nz'`.

Rules:
- Every function in an index expression must be `IMMUTABLE` (same input, same output, forever). `created_at::date` on a `timestamptz` depends on the session's `TimeZone`, so it fails with `functions in index expression must be marked IMMUTABLE`. Use `((created_at AT TIME ZONE 'UTC')::date)` and write queries with the same expression.
- After `ANALYZE`, Postgres keeps **statistics on the expression** itself, so it knows `'NZ'` is about 0.5% of rows. That alone can fix bad estimates on expression filters.

### JSON: B-tree on one key, or GIN on the document

| Index | Serves | Size |
|---|---|---|
| `((payload ->> 'country'))` B-tree | `payload ->> 'country' = 'NZ'`, ranges, sorting on that key | small |
| `USING gin (payload)` (`jsonb_ops`) | `@>`, `?`, `?|`, `?&`, `@?`, `@@` on any key | large |
| `USING gin (payload jsonb_path_ops)` | `@>`, `@?`, `@@` only | smaller than `jsonb_ops` |

A GIN index is the right call when queries filter on many different keys; a B-tree expression index wins when one key is queried a lot. Note the operator: a GIN index serves `payload @> '{"country": "NZ"}'`, **not** `payload ->> 'country' = 'NZ'`.

### Partial indexes
`CREATE INDEX ... WHERE <predicate>` indexes only matching rows:

```sql
CREATE INDEX events_purchase_created_idx ON events (created_at) WHERE kind = 'purchase';
```

It's smaller and cheaper to maintain, and great for "the few rows we care about" (`WHERE status = 'queued'` in lesson 006, `WHERE deleted_at IS NULL`). The planner uses it only when it can **prove** the query's `WHERE` implies the index predicate.

Gotcha: with a prepared statement `WHERE kind = $1`, a *generic* plan doesn't know `$1` is `'purchase'`, so it can't use the partial index. Postgres uses custom plans (with the actual value) for the first five executions, then may switch to a generic one; the setting `plan_cache_mode` (Postgres 12+) controls this.

**Drill:** replace your Q2 index with the partial index `events_purchase_created_idx` above (the check still passes: Q2 has `kind = 'purchase'` literally). In `drill.sql`, create a temporary `drill_full_idx ON events (kind, created_at)`, assert `pg_relation_size('events_purchase_created_idx') < pg_relation_size('drill_full_idx') / 10`, then drop `drill_full_idx`. Also assert that `EXPLAIN (FORMAT JSON) SELECT count(*) FROM events WHERE kind = 'click' AND created_at >= now() - interval '1 day'` does **not** mention `events_purchase_created_idx`.

---

## 5. Selectivity and planner statistics

### What the planner knows
`ANALYZE` (run by autovacuum, or by hand) samples rows and stores per-column statistics, readable in `pg_stats`:

| Column | Meaning |
|---|---|
| `null_frac` | fraction of NULLs |
| `n_distinct` | distinct values (negative = a fraction of the row count) |
| `most_common_vals`, `most_common_freqs` | the MCV list and how common each value is |
| `histogram_bounds` | bucket edges for the remaining values |
| `correlation` | how well physical row order matches value order (−1 to 1) |

`default_statistics_target = 100` means up to 100 MCVs and 100 histogram buckets, from a sample of 300 × 100 = 30,000 rows. For skewed columns raise it per column: `ALTER TABLE events ALTER COLUMN user_id SET STATISTICS 1000; ANALYZE events;`

### How selectivity picks the plan
- `kind = 'page_view'`: MCV says about 70%. Reading 70% of the rows through an index means random heap reads for almost every page, so a **Seq Scan** is cheaper.
- `kind = 'purchase'`: about 2%, 6000 rows spread over most pages. Often a **Bitmap Index Scan + Bitmap Heap Scan**: collect TIDs, sort them by page, read each page once.
- `user_id = 42`: about 30 rows. **Index Scan**.

`correlation` matters for range scans: with a value close to 1, matching rows sit on adjacent pages and an index range scan reads few pages. `id` here has correlation near 1; `created_at` is random (near 0), which is also why a BRIN index on `created_at` would be useless on this table.

### Correlated columns
The planner multiplies selectivities as if columns were independent. For `city = 'Paris' AND country = 'FR'` that underestimates badly. Extended statistics fix it:

```sql
CREATE STATISTICS addr_stats (dependencies, ndistinct, mcv) ON city, country FROM addresses;
ANALYZE addresses;
```

`dependencies` and `ndistinct` exist since Postgres 10, `mcv` since 12.

### When statistics go stale
After a bulk load or a big delete, statistics lag until autovacuum's next `ANALYZE`. A query plan that suddenly flips is often stale stats; check `last_analyze` and `last_autoanalyze` in `pg_stat_user_tables`. Run `ANALYZE` after loading data in migrations and tests (`check.sql` does exactly that).

### Finding unused indexes
`pg_stat_user_indexes.idx_scan` counts scans per index since the last stats reset. An index at 0 after weeks of normal traffic is a candidate to drop, but check replicas too: each server counts only its own scans.

**Drill:** in `drill.sql`, assert three facts about the data from the planner's point of view:
1. the frequency of `'page_view'` in `pg_stats` for `events.kind` is between 0.65 and 0.75 (hint: `most_common_freqs[array_position(most_common_vals::text::text[], 'page_view')]`);
2. `abs(correlation)` for `created_at` is below 0.1, and `correlation` for `id` is above 0.9;
3. `EXPLAIN (FORMAT JSON) SELECT * FROM events WHERE kind = 'page_view'` contains `Seq Scan` and no `Index`, even though your Q2 index starts with `kind` (if you did the section 4 drill, put the `(kind, created_at)` index back first to make the point).

---

## Further reading
- [PostgreSQL: Using EXPLAIN](https://www.postgresql.org/docs/current/using-explain.html)
- [PostgreSQL: Indexes](https://www.postgresql.org/docs/current/indexes.html) (multicolumn, expression, partial, index-only scans)
- [PostgreSQL: Statistics used by the planner](https://www.postgresql.org/docs/current/planner-stats.html)
- [PostgreSQL: Planner cost constants](https://www.postgresql.org/docs/current/runtime-config-query.html)
- [PostgreSQL: `pg_stats` view](https://www.postgresql.org/docs/current/view-pg-stats.html)
- [Use The Index, Luke](https://use-the-index-luke.com/)

Back to [the lesson](README.md).
