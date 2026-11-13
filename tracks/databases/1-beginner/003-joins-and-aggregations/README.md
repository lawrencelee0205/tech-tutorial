# 003 · Joins and aggregations

> Track: `databases` · Level: beginner · Time: ~25 min

## Why it matters (2 min)
Every report, dashboard and "how many users did X" question is a join plus an aggregate. The dangerous bugs here don't throw errors: they return a *plausible* wrong number. A dropped row from the wrong join type or a double-count from join fan-out can slip past review. AI-written SQL makes these mistakes too, and only someone who knows what the answer should be will catch them.

## Core concepts (8–10 min)

**Join types.** Which rows survive when there is no match:

| Join | Keeps |
|---|---|
| `JOIN` (inner) | only rows that match on both sides |
| `LEFT JOIN` | every row from the left side; right-side columns are `NULL` when nothing matches |
| `FULL JOIN` | every row from both sides |

**The classic LEFT JOIN bug.** A condition on the right table in `WHERE` silently turns the left join back into an inner join, because `NULL = 'paid'` is not true:

```sql
-- Wrong: customers without paid orders disappear
SELECT c.name, count(o.id) FROM customers c
LEFT JOIN orders o ON o.customer_id = c.id
WHERE o.status = 'paid' GROUP BY c.name;

-- Right: the filter is part of the match
... LEFT JOIN orders o ON o.customer_id = c.id AND o.status = 'paid' ...
```

Also: `count(*)` counts rows, so an unmatched customer still counts as 1. `count(o.id)` skips NULLs and gives 0.

**Fan-out.** Joining `orders` to `order_items` gives one row *per item*. A `count(o.id)` or `sum(o.shipping_cents)` after that join counts each order once per item. Aggregate to the right grain first (in a CTE or subquery), then join.

**GROUP BY vs HAVING.** `WHERE` filters rows *before* grouping; `HAVING` filters groups *after* aggregation (`HAVING sum(...) >= 10000`).

**Window functions** compute over related rows *without* collapsing them:

```sql
SELECT customer_id, order_id, total_cents,
       row_number()     OVER (PARTITION BY customer_id ORDER BY created_at) AS order_number,
       sum(total_cents) OVER (PARTITION BY customer_id ORDER BY created_at) AS running_total
FROM order_totals;
```

`PARTITION BY` is "per group", `ORDER BY` inside `OVER` makes aggregates running totals. Other common ones: `rank()`, `lag()`/`lead()` (previous/next row), and "latest row per group" via `row_number() ... = 1`.

## Hands-on (10–15 min)
`setup.sql` loads a tiny shop: `customers`, `products`, `orders` (status `paid` or `cancelled`), `order_items`. Only **paid** orders count as sales. In `exercise/views.sql` create three views with **exactly** these names and columns:

- `customer_paid_orders(customer_id, name, paid_orders)`: every customer, with 0 if they have no paid orders
- `category_revenue(category, revenue_cents)`: revenue per product category, only categories with at least 10000 cents
- `paid_order_history(customer_id, order_id, total_cents, order_number, running_total_cents)`: one row per paid order, numbered per customer by `created_at`, with that customer's running total

```bash
cd tracks/databases
./check.sh 1-beginner/003-joins-and-aggregations
```

Done = `PASS`. The check compares your views with answers worked out by hand, and the `FAIL` message shows what you returned. Explore the data first in a SQL shell (`SET search_path TO lesson;` after a first run of the check).

## Check yourself
1. You `LEFT JOIN orders` and add `WHERE o.created_at > '2024-01-01'`. What happens to customers without orders?
2. A dashboard shows revenue twice as high as finance reports. The query joins `orders`, `order_items` and `shipments`. What is the likely cause?
3. How would you get each customer's *latest* paid order with a window function?

<details>
<summary>Answers</summary>

1. They disappear: their `o.created_at` is NULL, the comparison isn't true, and the row is filtered out. Move the condition into `ON` (or write `WHERE o.id IS NULL OR ...` if that is really what you mean).
2. Fan-out: an order with 2 items and 2 shipments produces 4 rows, so the item amounts are summed twice. Aggregate items and shipments separately to one row per order, then join.
3. `row_number() OVER (PARTITION BY customer_id ORDER BY created_at DESC) AS rn` in a subquery or CTE, then `WHERE rn = 1`. (Postgres also has `SELECT DISTINCT ON (customer_id) ... ORDER BY customer_id, created_at DESC`.)

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (join types, the LEFT JOIN filter trap, fan-out, GROUP BY and HAVING, window functions), each with a drill
- [PostgreSQL tutorial: window functions](https://www.postgresql.org/docs/current/tutorial-window.html)
- [PostgreSQL: table expressions (joins, GROUP BY, HAVING)](https://www.postgresql.org/docs/current/queries-table-expressions.html)

## Next
→ [004 · Constraints and data integrity](../004-constraints-and-data-integrity/)
