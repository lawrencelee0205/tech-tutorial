# 003 · Deep dive: Joins and aggregations

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: one more view in `exercise/views.sql`. `./check.sh 1-beginner/003-joins-and-aggregations` must still print `PASS`, and a scratch file `drill.sql`, run right after the check, compares your view with an answer worked out by hand.

How to run a drill (from `tracks/databases`, Postgres 17 as in the track README):

```bash
./check.sh 1-beginner/003-joins-and-aggregations \
  && docker compose exec -T db psql -U learn -d learn -v ON_ERROR_STOP=1 < drill.sql
```

`check.sh` leaves the `lesson` schema loaded, so start `drill.sql` with `SET search_path TO lesson;`. The check only reads, so the shop data is exactly as in `setup.sql`. Assertions use the same style as `check.sql`: build a string with `string_agg(format(...))` and compare it with `IS DISTINCT FROM`. Keep `drill.sql` out of git.

The paid orders, for working answers out by hand:

| order | customer | lines | total |
|---|---|---|---|
| 1 | Ada | Keyboard 1 × 5000, Mouse 2 × 2000 | 9000 |
| 2 | Ada | IDE license 1 × 12000 | 12000 |
| 4 | Linus | Sticker 10 × 300, Mouse 1 × 2000 | 5000 |
| 6 | Linus | IDE license 1 × 12000, Sticker 2 × 300 | 12600 |

Cancelled: order 3 (Ada), order 5 (Grace). Ken has no orders.

Contents:
1. [Join types](#1-join-types)
2. [The LEFT JOIN filter trap](#2-the-left-join-filter-trap)
3. [Fan-out](#3-fan-out)
4. [GROUP BY and HAVING](#4-group-by-and-having)
5. [Window functions](#5-window-functions)

---

## 1. Join types

### Beyond inner and left

| Join | Returns |
|---|---|
| `JOIN` / `INNER JOIN` | pairs that match |
| `LEFT JOIN` | every left row, matched or padded with NULLs |
| `RIGHT JOIN` | the mirror image; rewrite as a `LEFT JOIN` for readability |
| `FULL JOIN` | every row from both sides; good for reconciling two lists |
| `CROSS JOIN` | every combination (n × m rows); used for calendars and "every product × every month" grids |
| `LATERAL` | the right side may refer to columns of the left, like a per-row subquery |

### Semi-joins and anti-joins
"Customers who have at least one paid order" is not a join you want to aggregate afterwards. It's a **semi-join**, and `EXISTS` says it directly without creating duplicate rows:

```sql
SELECT c.* FROM customers c
WHERE EXISTS (SELECT 1 FROM orders o WHERE o.customer_id = c.id AND o.status = 'paid');
```

"Customers with no paid orders" is an **anti-join**: `NOT EXISTS (...)`, or `LEFT JOIN ... WHERE o.id IS NULL`. The planner turns both into the same `Anti Join` node.

### The `NOT IN` trap
```sql
SELECT 1 WHERE 3 NOT IN (1, 2);      -- one row
SELECT 1 WHERE 3 NOT IN (1, NULL);   -- zero rows!
```
`3 NOT IN (1, NULL)` means `3 <> 1 AND 3 <> NULL`, which is `true AND unknown`, which is `unknown`. If the subquery in `x NOT IN (SELECT ...)` can return a single NULL, the whole query returns nothing. Postgres also doesn't turn `NOT IN (subquery)` into an anti-join (at best it uses a hashed subplan, which degrades badly when the subquery result is large). Use `NOT EXISTS`.

### How Postgres executes joins
`EXPLAIN` (lesson 002) shows one of three algorithms:
- **Nested Loop:** for each outer row, look up matches (ideally through an index). Best when the outer side is small.
- **Hash Join:** build a hash table of the smaller side, probe it with the other. Good for large unsorted inputs and equality joins.
- **Merge Join:** walk two inputs sorted on the join key. Good when both are already sorted, for example by an index.

The planner picks using row estimates, so wrong estimates (lesson 002, section 5) lead to the wrong join algorithm.

### `USING` and `NATURAL`
`JOIN orders USING (customer_id)` joins on equally named columns and outputs the column once. `NATURAL JOIN` joins on **all** equally named columns, so adding an unrelated `created_at` to both tables silently changes the join. Avoid `NATURAL`.

**Drill:** add a view `customers_without_paid_orders(customer_id, name)` using `NOT EXISTS`. In `drill.sql` assert:

```sql
DO $$
DECLARE got text;
BEGIN
    SELECT string_agg(format('%s:%s', customer_id, name), ', ' ORDER BY customer_id)
    INTO got FROM customers_without_paid_orders;
    IF got IS DISTINCT FROM '3:Grace, 4:Ken' THEN
        RAISE EXCEPTION 'FAIL: customers_without_paid_orders expected "3:Grace, 4:Ken", got "%"', got;
    END IF;
END $$;
```

Then write the same view with `LEFT JOIN ... IS NULL`, and compare both plans with `EXPLAIN`.

---

## 2. The LEFT JOIN filter trap

### Why it happens
SQL evaluates `FROM ... JOIN ... ON` first, then `WHERE`. The `LEFT JOIN` produces Ken with `o.status = NULL`, and then `WHERE o.status = 'paid'` evaluates `NULL = 'paid'`, which is unknown, so Ken's row goes. The left join did its job and the `WHERE` undid it.

| Condition on the right table | Effect |
|---|---|
| in `ON` | decides which right rows match; unmatched left rows survive with NULLs |
| in `WHERE` | filters the joined result; unmatched left rows are dropped |
| `WHERE o.id IS NULL` | keeps **only** unmatched left rows (anti-join) |

A condition on the **left** table belongs in `WHERE`: putting `c.name = 'Ada'` in the `ON` of a left join doesn't filter customers, it just stops the others from matching anything.

### NULL-aware aggregates
- `count(*)` counts rows; `count(o.id)` counts non-NULL values. After a left join, use a column from the right side.
- `sum`, `avg`, `min`, `max` over zero non-NULL values return **NULL**, not 0. Ken's spend is `NULL` unless you write `coalesce(sum(...), 0)`.
- `avg` ignores NULLs; it's the average of the values that exist, not of all rows.

### `FILTER`: conditional aggregates
To count several things in one pass, attach a condition to each aggregate:

```sql
SELECT c.id,
       count(*)           FILTER (WHERE o.status = 'paid')      AS paid,
       count(o.id)        FILTER (WHERE o.status = 'cancelled') AS cancelled
FROM customers c
LEFT JOIN orders o ON o.customer_id = c.id
GROUP BY c.id;
```

`FILTER` is standard SQL (Postgres 9.4+) and reads better than `sum(CASE WHEN ... THEN 1 ELSE 0 END)`. Here the join condition has no status filter, because each aggregate picks its own rows.

**Drill:** add a view `customer_order_counts(customer_id, name, paid_orders, cancelled_orders)` with one `LEFT JOIN` and two `FILTER`ed counts. In `drill.sql`, assert the `format('%s:%s:%s', customer_id, paid_orders, cancelled_orders)` string, ordered by `customer_id`, is `'1:2:1, 2:2:0, 3:0:1, 4:0:0'`. Make sure Ken shows 0 and 0, not 1.

---

## 3. Fan-out

### Grain
Every query result has a **grain**: what one row means. `orders` is one row per order. `orders JOIN order_items` is one row per order *line*. Any aggregate of an order-level column after that join counts each order once per line:

```sql
-- Wrong: order 1 has two lines, so Ada's paid_orders comes out as 3, not 2
SELECT o.customer_id, count(o.id) AS paid_orders, sum(oi.quantity * oi.unit_price_cents) AS paid_cents
FROM orders o JOIN order_items oi ON oi.order_id = o.id
WHERE o.status = 'paid'
GROUP BY o.customer_id;
```

The sum is right (it's at line grain) and the count is wrong (it's at order grain). Joining two independent child tables (items and shipments) multiplies both.

### Detecting it
Before trusting a join, compare row counts: `SELECT count(*)` on the base table vs the joined result. If they differ and you didn't expect them to, something fans out. Knowing which columns are unique (the primary key of each table) tells you in advance: joining on a key that is unique on the other side can't multiply rows.

### Fixes, in order of preference
1. **Aggregate first, then join.** Reduce each child to the parent's grain in a CTE or subquery, then join one row to one row. This is what the reference solution's `order_totals` does.
2. **`count(DISTINCT o.id)`** fixes counts, but **not sums**: `sum(DISTINCT amount)` drops two different orders that happen to have the same amount. Treat `DISTINCT` inside aggregates as a smell.
3. **`LATERAL` subquery** per parent row, when you need something like "the latest 3 items per order".

```sql
WITH paid_totals AS (               -- one row per paid order
    SELECT o.id, o.customer_id, sum(oi.quantity * oi.unit_price_cents) AS total_cents
    FROM orders o JOIN order_items oi ON oi.order_id = o.id
    WHERE o.status = 'paid'
    GROUP BY o.id
)
SELECT ...                          -- now join customers to paid_totals: no fan-out
```

### Gotcha: `DISTINCT` as a patch
`SELECT DISTINCT` after a join that fans out hides the duplicate rows but not the doubled aggregates, and it costs a sort or hash over the whole result. If you need `DISTINCT` to make a join "look right", find the grain mismatch instead.

**Drill:** add a view `customer_spend(customer_id, name, paid_orders, paid_cents)` with one row per customer (Grace and Ken included, with 0 and 0, not NULL). First write it with a single join over `customers`, `orders` and `order_items` and watch Ada's `paid_orders` come out wrong; then fix it by aggregating to order grain first. In `drill.sql`, assert the `format('%s:%s:%s', customer_id, paid_orders, paid_cents)` string is `'1:2:21000, 2:2:17600, 3:0:0, 4:0:0'`.

---

## 4. GROUP BY and HAVING

### Logical order of evaluation
A `SELECT` is evaluated (logically) in this order, which explains most "column does not exist" errors:

1. `FROM` and `JOIN`
2. `WHERE`: row filter
3. `GROUP BY`: collapse rows into groups
4. `HAVING`: group filter, may use aggregates
5. `SELECT`: compute output columns (window functions run here)
6. `DISTINCT`
7. `ORDER BY`
8. `LIMIT` / `OFFSET`

So an alias defined in `SELECT` can't be used in `WHERE` or `HAVING` (they run earlier), but can be used in `ORDER BY`. Postgres additionally allows output column names and positions in `GROUP BY`, but repeating the expression is clearer.

### What may appear in `SELECT`
Each output column must be in `GROUP BY`, inside an aggregate, or **functionally dependent** on a grouped primary key. That's why the reference solution can `GROUP BY o.id` and still select `o.customer_id`: Postgres knows `id` is the primary key of `orders`. It works for primary keys only, not for `UNIQUE` columns.

### Put filters in `WHERE` when you can
`HAVING status = 'paid'` (if `status` is grouped) gives the same answer as `WHERE status = 'paid'`, but `WHERE` filters before grouping, so less work. `HAVING` is for conditions on aggregates.

### Aggregate result types
| Aggregate | Input | Result |
|---|---|---|
| `count` | anything | `bigint` |
| `sum` | `integer` | `bigint` |
| `sum` | `bigint`, `numeric` | `numeric` |
| `avg` | `integer`, `bigint` | `numeric` |

`string_agg(x, ', ' ORDER BY x)` and `array_agg(x ORDER BY x)` take their own `ORDER BY`; without it the order of elements is not guaranteed. `check.sql` relies on that.

### Subtotals in one query: `ROLLUP`, `CUBE`, `GROUPING SETS`
```sql
GROUP BY ROLLUP (category)          -- one row per category, plus a grand total row
GROUP BY GROUPING SETS ((category), (customer_id), ())   -- several groupings at once
```
In the extra rows the rolled-up column is NULL. `GROUPING(category)` returns 1 on those rows, so you can tell "total" from a real NULL category. `HAVING` applies to the total row too.

**Drill:** add a view `category_revenue_rollup(category, revenue_cents)` over paid orders with `GROUP BY ROLLUP (p.category)`, labelling the total row `'TOTAL'` with `CASE WHEN GROUPING(p.category) = 1 ...`. No `HAVING`. In `drill.sql`, assert the view has 4 rows, `'merch'` has 3600, and `'TOTAL'` has 38600 (the sum of the four paid order totals).

---

## 5. Window functions

### Anatomy
```sql
fn(...) OVER (PARTITION BY p ORDER BY o ROWS BETWEEN ... AND ...)
```
- `PARTITION BY`: which rows form the window (like a group, but rows aren't collapsed).
- `ORDER BY`: order inside the partition; required for ranking, `lag`/`lead` and running totals.
- **frame**: which rows of the partition an aggregate sees, relative to the current row.

### The default frame and ties
With `ORDER BY` and no frame clause, the frame is `RANGE BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW`. `RANGE` includes the current row's **peers**, all rows with an equal `ORDER BY` value. Two orders at the same `created_at` therefore both show the running total *including each other*:

```sql
SELECT v, sum(v) OVER (ORDER BY k)                                          AS range_sum,
          sum(v) OVER (ORDER BY k ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS rows_sum
FROM (VALUES (1, 10), (2, 20), (2, 30)) AS t(k, v);
-- range_sum: 10, 60, 60      rows_sum: 10, 30, 60 (order of the tied rows not guaranteed)
```

Fix ties properly by making the order unique (`ORDER BY created_at, id`), then the frame choice stops mattering. Without an `ORDER BY` in `OVER`, the frame is the whole partition: `sum(x) OVER (PARTITION BY p)` is the partition total on every row, handy for "share of total".

### Ranking

| Function | Ties `100, 90, 90, 80` |
|---|---|
| `row_number()` | 1, 2, 3, 4 (ties broken arbitrarily) |
| `rank()` | 1, 2, 2, 4 |
| `dense_rank()` | 1, 2, 2, 3 |

### Looking at neighbours
`lag(x)` and `lead(x)` return the value from the previous or next row in the window's order (NULL at the edges, or a default: `lag(x, 1, 0)`). Use them for "time since previous order", "change vs last month", detecting gaps.

### Filtering on a window result
Window functions run after `WHERE` and `HAVING`, so `WHERE row_number() OVER (...) = 1` is an error. Wrap it in a subquery or CTE and filter outside. Postgres has no `QUALIFY` clause. For "latest row per group" there is also the Postgres-specific `DISTINCT ON`:

```sql
SELECT DISTINCT ON (customer_id) customer_id, id, created_at
FROM orders WHERE status = 'paid'
ORDER BY customer_id, created_at DESC;   -- the ORDER BY must start with the DISTINCT ON columns
```

### Named windows
When several functions share a window, define it once: `... OVER w ... WINDOW w AS (PARTITION BY customer_id ORDER BY created_at)`, as the reference solution does.

**Drill:** add a view `paid_order_gaps(customer_id, order_id, days_since_previous)` with one row per paid order, where `days_since_previous` is the number of whole days since that customer's previous paid order (NULL for the first). Use `lag(created_at)` and `extract(day FROM ...)` on the interval. In `drill.sql`, assert `format('%s/%s/%s', customer_id, order_id, coalesce(days_since_previous::text, '-'))` ordered by `customer_id, order_id` gives `'1/1/-, 1/2/36, 2/4/-, 2/6/45'` (2024 is a leap year).

---

## Further reading
- [PostgreSQL: Table expressions (joins, `GROUP BY`, `HAVING`, `GROUPING SETS`, `LATERAL`)](https://www.postgresql.org/docs/current/queries-table-expressions.html)
- [PostgreSQL tutorial: Window functions](https://www.postgresql.org/docs/current/tutorial-window.html)
- [PostgreSQL: Window function calls (frame clauses)](https://www.postgresql.org/docs/current/sql-expressions.html#SYNTAX-WINDOW-FUNCTIONS)
- [PostgreSQL: Aggregate functions](https://www.postgresql.org/docs/current/functions-aggregate.html)
- [PostgreSQL: Subquery expressions (`EXISTS`, `NOT IN`)](https://www.postgresql.org/docs/current/functions-subquery.html)

Back to [the lesson](README.md).
