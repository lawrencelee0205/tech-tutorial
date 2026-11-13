# 001 · Relational modeling basics

> Track: `databases` · Level: beginner · Time: ~25 min

## Why it matters (2 min)
Code can be rewritten in a weekend; a bad schema with five years of data in it can't. The schema is where business rules become guarantees. AI tools happily generate tables, but deciding what must *never* be true in your data (an order without a customer, a negative price) takes understanding the business, and that's your job.

## Core concepts (8–10 min)

**Entities and relationships.** Find the nouns (customer, book, order) and how they relate:

```
customers 1 ──< orders 1 ──< order_items >── 1 books
```

- One-to-many: put a foreign key on the "many" side (`orders.customer_id`).
- Many-to-many: add a **join table** (`order_items`), usually with a composite primary key `(order_id, book_id)`.

**Keys.**
- *Surrogate key*: `id bigint GENERATED ALWAYS AS IDENTITY`. Stable and meaningless, good for joins.
- *Natural key*: something real like `isbn` or `email`. Keep it as `UNIQUE`, but don't use it as the primary key, because real-world identifiers change.

**Constraints are your last line of defense.** Application validation has bugs; the database enforces rules for *every* writer, including scripts, migrations and the other service.

| Constraint | Guards against |
|---|---|
| `NOT NULL` | missing data |
| `UNIQUE` | duplicates |
| `CHECK (price_cents >= 0)` | invalid values |
| `REFERENCES ... ON DELETE RESTRICT` | orphans: can't delete a parent that still has children |
| `REFERENCES ... ON DELETE CASCADE` | children that make no sense without their parent are deleted with it |

**Money.** Store integer cents (`price_cents integer`) or `numeric`, never `float`: 0.1 + 0.2 ≠ 0.3.

**Snapshot prices.** `order_items.unit_price_cents` copies the price at purchase time. If the book's price changes later, old orders must not change. This is deliberate duplication, and it's a business decision, not a normalization mistake.

## Hands-on (10–15 min)
Complete `exercise/schema.sql`. Use **exactly** these table and column names (the check depends on them):

- `books(id, isbn, title, price_cents)`
- `orders(id, customer_id, status, created_at)`
- `order_items(order_id, book_id, quantity, unit_price_cents)`

The rules are in the TODO comments. Then:

```bash
cd tracks/databases
docker compose up -d
./check.sh 1-beginner/001-relational-modeling-basics
```

Done = `PASS`. A `FAIL: ...` message tells you which rule isn't enforced yet.

## Check yourself
1. Why `ON DELETE RESTRICT` for orders → customers, but `CASCADE` for order_items → orders?
2. Why not make `email` the primary key of `customers`?
3. A teammate says "we validate prices in the API, the CHECK constraint is redundant." Your answer?

<details>
<summary>Answers</summary>

1. Orders are business records (accounting, legal); losing them because someone deleted a customer is a disaster. Order items have no meaning without their order.
2. Emails change. Every foreign key pointing at it would need updating, and it's personal data you may need to erase.
3. The API is one of many writers (backfills, admin scripts, a future service). The constraint holds for all of them, and it costs almost nothing.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (entities and relationships, keys, constraints, money and numeric types, snapshot prices), each with a drill
- [PostgreSQL: constraints](https://www.postgresql.org/docs/current/ddl-constraints.html)

## Next
→ [002 · Indexes and EXPLAIN](../002-indexes-and-explain/)
