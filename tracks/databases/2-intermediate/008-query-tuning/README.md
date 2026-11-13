# 008 · Query tuning

> Track: `databases` · Level: intermediate · Time: ~30 min

## Why it matters (2 min)
Lesson 002 was "add the right index". Real slow queries are often *written* in a way no index can help: a function wrapped around a column, `NOT IN` with NULLs, `OFFSET 100000`. A tool can rewrite a query, but only someone reading the plan can say whether the rewrite is faster *and* still returns the same rows. The second part is the one that gets skipped.

## Core concepts (8–10 min)

**Read plans with real numbers:** `EXPLAIN (ANALYZE, BUFFERS) <query>`. What to look at, in order:
1. **Estimated vs actual rows** (`rows=10` vs `actual ... rows=48000`). A big mismatch means the planner is working from bad statistics: run `ANALYZE`, consider `CREATE STATISTICS` for correlated columns.
2. **Where the time goes**: actual time is per loop; multiply by `loops`.
3. **Rows Removed by Filter**: work done and thrown away; often an index opportunity.
4. **Buffers**: `shared hit` (memory) vs `read` (disk). `Sort Method: external merge` means the sort spilled to disk (`work_mem`).

**Anti-patterns and their rewrites:**

| Pattern | Problem | Rewrite |
|---|---|---|
| `WHERE date(created_at) = '2024-03-01'` | expression hides the column from its index | `created_at >= '2024-03-01' AND created_at < '2024-03-02'` |
| `WHERE id NOT IN (SELECT customer_id ...)` | one NULL in the subquery → **zero rows**; can't become an anti join | `WHERE NOT EXISTS (SELECT 1 ... WHERE o.customer_id = c.id)` |
| `ORDER BY created_at DESC OFFSET 100000 LIMIT 50` | reads and discards 100k rows; pages shift when rows are inserted | keyset: `WHERE (created_at, id) < ($last_created_at, $last_id) ORDER BY created_at DESC, id DESC LIMIT 50` |
| `WHERE a = 1 OR b = 2` | one index can't serve both | `UNION` of two indexed queries, or two indexes + BitmapOr |
| `WHERE int_col = 42.0` (a numeric literal) | the column is cast to `numeric` for every row, so its index can't be used | compare with a value of the column's own type |

**Sargable** ("Search ARGument ABLE") = the predicate has the bare column on one side, so a B-tree can jump to it.

**Keyset pagination** needs a *unique* sort order, hence `(created_at, id)`, and a matching index so Postgres reads the index from the cursor and stops after `LIMIT` rows, with no `Sort` node.

**Tuning loop:** measure (`pg_stat_statements` shows which queries cost the most in total) → `EXPLAIN (ANALYZE, BUFFERS)` → change one thing → verify the plan *and* that the result is identical.

## Hands-on (10–15 min)
`setup.sql` loads `customers(id, name)` (10k) and `orders(id, customer_id, created_at, total_cents)` (200k in 2024, ~1% guest orders with `customer_id IS NULL`). `exercise/tuning.sql` already contains three working-but-flawed views. Fix them, keeping names and columns, and add **at most 2 indexes** on `orders`:

- `orders_on_day`: orders on 2024-03-01 UTC. Must use an index condition.
- `customers_without_orders(id, name)`: must return the right rows *and* be planned as an anti join.
- `orders_next_page`: 50 orders after the cursor `(2024-06-01 00:00 UTC, id 100000)`, newest first. Must read an index from the cursor with no `Sort`.

```bash
cd tracks/databases
./check.sh 2-intermediate/008-query-tuning           # fails at first, but leaves the data loaded
docker compose exec db psql -U learn -d learn -c "SET search_path TO lesson; EXPLAIN (ANALYZE, BUFFERS) SELECT * FROM orders_on_day;"
```

Done = `PASS`. The check compares each view's rows with a reference query and inspects the plan with `EXPLAIN (FORMAT JSON)`.

## Check yourself
1. `customers_without_orders` with `NOT IN` returned 0 rows. Walk through why, for one customer who really has no orders.
2. Why does keyset pagination need `id` in the cursor and the index, not just `created_at`?
3. A plan shows `rows=5` estimated, `rows=90000` actual, then a Nested Loop. What's likely going on and what do you try first?

<details>
<summary>Answers</summary>

1. `7 NOT IN (1, 2, NULL, ...)` means `7 <> 1 AND 7 <> 2 AND 7 <> NULL ...`. `7 <> NULL` is NULL, so the whole AND is NULL (not true), and the row is filtered out. That holds for every customer as soon as one guest order exists.
2. Many orders can share a `created_at`. With only the timestamp, a cursor either skips or repeats rows with the same value at a page boundary. `(created_at, id)` is unique, so "after the last row" is exact, and the composite index lets Postgres start reading right there.
3. The planner underestimated a step and picked a plan that's good for 5 rows (nested loop) but terrible for 90k. Run `ANALYZE` (stale stats), check for correlated columns (`CREATE STATISTICS`), or for a predicate it can't estimate (a function on a column). Fix the estimate rather than forcing the plan.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (reading EXPLAIN, statistics and estimates, sargable predicates, NOT IN and anti joins, keyset pagination, the tuning loop), each with a drill
- [PostgreSQL: using EXPLAIN](https://www.postgresql.org/docs/current/using-explain.html)
- [Use The Index, Luke: pagination done the right way](https://use-the-index-luke.com/no-offset)
- [pg_stat_statements](https://www.postgresql.org/docs/current/pgstatstatements.html)

## Next
→ [009 · Replication and read replicas](../../3-advanced/009-replication-and-read-replicas/)
