# 004 · Deep dive: Constraints and data integrity

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small extension of `exercise/schema.sql`. `./check.sh 1-beginner/004-constraints-and-data-integrity` must still print `PASS`, and most drills add assertions in a scratch file `drill.sql` that you run right after the check.

How to run a drill (from `tracks/databases`, Postgres 17 as in the track README):

```bash
./check.sh 1-beginner/004-constraints-and-data-integrity \
  && docker compose exec -T db psql -U learn -d learn -v ON_ERROR_STOP=1 < drill.sql
```

`check.sh` leaves the `lesson` schema loaded. Start `drill.sql` with `SET search_path TO lesson, public;` (`public` because that's where `btree_gist` may live). What the check leaves behind: team `100` (`Core`, owner user `100`), users `ada@example.com` (id 100), a soft-deleted `grace@example.com` and a live one, and bookings in rooms `Blue` and `Green` on 2025-01-10. Assertions use the same style as `check.sql`: a `DO` block with `BEGIN ... EXCEPTION WHEN <condition> THEN ... END` sub-blocks that raise `FAIL: ...`. Keep `drill.sql` out of git.

Contents:
1. [Why the database, not the app](#1-why-the-database-not-the-app)
2. [Domains](#2-domains)
3. [Partial and expression unique indexes](#3-partial-and-expression-unique-indexes)
4. [Exclusion constraints](#4-exclusion-constraints)
5. [Deferrable constraints](#5-deferrable-constraints)
6. [Generated columns](#6-generated-columns)

---

## 1. Why the database, not the app

### Check-then-act is a race
"SELECT to see if it's free, then INSERT" has a gap between the two statements. Under the default `READ COMMITTED` isolation (lesson 005), nothing stops another transaction from passing the same check in that gap. Higher isolation doesn't rescue you cheaply either: `REPEATABLE READ` doesn't detect it at all (two inserts don't conflict on any existing row), and `SERIALIZABLE` does but turns it into retries.

A unique or exclusion constraint closes the gap because it is backed by an **index**, and the index check is done at insert time, against *all* rows, including ones inserted by transactions that haven't committed yet:

| Second inserter sees a conflicting row that is... | What happens |
|---|---|
| committed | error immediately (`23505 unique_violation` or `23P01 exclusion_violation`) |
| inserted by a transaction still in progress | **waits** for that transaction to finish |
| ...which then commits | error |
| ...which then rolls back | the insert succeeds |

### Turning violations into API responses
Constraint violations are expected outcomes, not bugs. Map them in one place: `23505`/`23P01` to `409 Conflict`, `23514 check_violation` and `23502 not_null_violation` to `422`, `23503 foreign_key_violation` to `409` or `422` depending on the endpoint. The constraint name (in the error's `constraint_name` field, which drivers expose) tells you *which* rule fired, so name constraints deliberately.

### Defense in depth
Keep validating in the app too: it gives better error messages and fails before the round trip. The database rule is the one that holds for every writer and every interleaving.

**Drill:** see the wait with your own eyes. Open two `psql` sessions (`docker compose exec db psql -U learn -d learn`, then `SET search_path TO lesson, public;`) after a check run. In A: `BEGIN; INSERT INTO bookings (room, user_id, during) VALUES ('Red', 100, '[2025-02-01 09:00+00, 2025-02-01 10:00+00)');`. In B, insert an overlapping `Red` booking: it hangs. `COMMIT` in A, and B fails with `conflicting key value violates exclusion constraint`. Repeat with `ROLLBACK` in A: B succeeds.

---

## 2. Domains

### What a domain gives you
A domain is a named type with constraints. Every column, function parameter and cast to that type is checked:

```sql
CREATE DOMAIN positive_cents AS bigint CHECK (VALUE > 0);
SELECT 5::positive_cents;    -- ok
SELECT (-5)::positive_cents; -- ERROR: value for domain positive_cents violates check constraint
```

Good candidates: emails, slugs, currency codes (`CHECK (VALUE ~ '^[A-Z]{3}$')`), positive amounts, percentages. One definition, many columns, one place to change the rule.

### Changing a domain later
`ALTER DOMAIN ... ADD CONSTRAINT` checks every existing column that uses the domain, which can be slow on big tables. Add it `NOT VALID` first (new values only), then `ALTER DOMAIN ... VALIDATE CONSTRAINT`.

### Gotchas
- **Put `NOT NULL` on the column, not the domain.** Postgres can produce a NULL of a domain type that has `NOT NULL` anyway, for example from an outer join, and the docs recommend column-level `NOT NULL` instead.
- **Regex email validation is a sanity check, not validation.** Real addresses can contain characters most regexes reject. Keep the regex loose (`something@something.something`) and prove ownership by sending an email.
- **Case.** A domain doesn't make comparisons case-insensitive. That's why the lesson uses a unique index on `lower(email)`. The `citext` extension is an alternative: a case-insensitive text type.
- **Length.** `text` has no length limit. Add one in the domain if you care: `CHECK (length(VALUE) <= 254)`. There is no performance difference between `text` and `varchar(n)` in Postgres; the limit is purely a constraint.

**Drill:** add a domain `room_name` for `bookings.room` that accepts a capitalised name of letters and spaces, at most 30 characters (`'Blue'` and `'Green'` must still pass). Add `length(VALUE) <= 254` to `email_address`. In `drill.sql`, assert that inserting a booking for room `'blue'` raises `check_violation`, and that an email of 300 characters ending in `@example.com` does too.

---

## 3. Partial and expression unique indexes

### Unique constraint vs unique index
`UNIQUE (email)` creates a unique index behind the scenes. A unique **index** can do more: index an expression (`lower(email)`) and have a `WHERE` clause (partial). What it can't do: be declared `DEFERRABLE` (section 5). It also has no row in `pg_constraint`: it exists only as an index.

### The query must match the index
`users_live_email_idx` is on `lower(email)` among `deleted_at IS NULL` rows. A login lookup must use the same expression to be fast:

```sql
SELECT * FROM users WHERE lower(email) = lower($1) AND deleted_at IS NULL;  -- uses the index
SELECT * FROM users WHERE email = $1;                                       -- doesn't
```

### Upserts against an expression or partial index
`INSERT ... ON CONFLICT` has to name ("infer") the unique index it should treat as the conflict. For an expression index, put the expression in its own parentheses; for a partial index, repeat the predicate:

```sql
INSERT INTO users (team_id, email) VALUES ($1, $2)
ON CONFLICT ((lower(email))) WHERE deleted_at IS NULL
DO NOTHING;
```

`ON CONFLICT` is safe under concurrency: it either inserts or detects the conflict atomically, without the check-then-act race.

### NULLs in unique indexes
By default NULLs are distinct, so `UNIQUE (team_id, slug)` allows many rows with `slug IS NULL`. Postgres 15+ has `UNIQUE NULLS NOT DISTINCT`. Before 15, the usual trick is a partial index `WHERE slug IS NULL` on `(team_id)` alone.

### Soft-delete patterns

| Pattern | Unique among live rows | Notes |
|---|---|---|
| `deleted_at timestamptz` + partial unique index | yes | the lesson's approach; every query must remember `deleted_at IS NULL` (a view helps) |
| `is_deleted boolean` + partial unique index | yes | loses *when* it was deleted |
| move rows to an archive table | yes (plain `UNIQUE`) | live table stays clean; restores are more work |

**Drill:** in `drill.sql`, run the `ON CONFLICT` insert above with team `100` and `'ADA@example.com'`, and assert it raised nothing and that exactly one live user has `lower(email) = 'ada@example.com'`. Then try `ON CONFLICT (email)` and read the error: there is no unique index on plain `email` for Postgres to infer.

---

## 4. Exclusion constraints

### How they generalise `UNIQUE`
`EXCLUDE USING gist (room WITH =, during WITH &&)` means: reject a new row if some existing row has `room = new.room` **and** `during && new.during`. A unique constraint is the special case where every operator is `=`. The index method must support every operator: GiST supports `&&` on ranges, and `btree_gist` adds `=` on plain types such as `text` to GiST.

### Range details that bite
- **Bounds.** `[a, b)` includes `a` and excludes `b`, so 10–11 and 11–12 don't overlap. Constructor functions default to `[)`: `tstzrange(a, b)` equals `'[a, b)'`.
- **Empty ranges.** `'[a, a)'` is `empty`, and an empty range overlaps nothing, so it slips past the constraint. Its `upper()` and `lower()` are NULL, so `duration_minutes` would be NULL too. Add `CHECK (NOT isempty(during))`.
- **Infinite bounds.** `'[2025-01-10 10:00+00,)'` is unbounded above and blocks the room forever. `CHECK (NOT upper_inf(during))` if that is not allowed.
- **Reversed bounds** (`lower > upper`) are rejected by the range constructor itself.

### Other uses
- No overlapping prices for one product: `EXCLUDE USING gist (product_id WITH =, valid_during WITH &&)`.
- At most one active subscription per user: often simpler as a partial unique index `(user_id) WHERE status = 'active'`.
- **Postgres 18** adds temporal keys: `PRIMARY KEY (room, during WITHOUT OVERLAPS)` and `UNIQUE (... WITHOUT OVERLAPS)`, built on the same GiST machinery. On 17, exclusion constraints are the way.

### Limits
- `ON CONFLICT DO UPDATE` can't use an exclusion constraint as its arbiter; only `DO NOTHING` works with them.
- GiST indexes are bigger and slower to update than B-trees. Fine for bookings, think twice for a high-write table.
- Like unique constraints, a conflicting in-progress insert makes you wait (section 1).

**Drill:** add `CHECK (NOT isempty(during))` and `CHECK (NOT lower_inf(during) AND NOT upper_inf(during))` to `bookings`. In `drill.sql`, assert that inserting `during = 'empty'` raises `check_violation`, that `'[2025-03-01 10:00+00,)'` does too, and that `'[2025-03-01 10:00+00, 2025-03-01 10:00+00)'` is also rejected (it normalises to `empty`).

---

## 5. Deferrable constraints

### Three settings

| Declaration | Checked |
|---|---|
| (default) `NOT DEFERRABLE` | immediately; for `UNIQUE`/`PRIMARY KEY`, after **each row** |
| `DEFERRABLE INITIALLY IMMEDIATE` | at the end of each statement, unless a transaction runs `SET CONSTRAINTS ... DEFERRED` |
| `DEFERRABLE INITIALLY DEFERRED` | at `COMMIT`, unless a transaction runs `SET CONSTRAINTS ... IMMEDIATE` |

Only `UNIQUE`, `PRIMARY KEY`, `EXCLUDE` and foreign keys can be deferrable. `CHECK` and `NOT NULL` are always immediate.

### The per-row uniqueness surprise
A non-deferrable unique constraint is checked as each row is updated, not when the statement ends. Shifting a list:

```sql
UPDATE rooms SET sort_order = sort_order + 1;   -- may fail: row 1 becomes 2 while row 2 still exists
```

The SQL standard checks at the end of the statement; Postgres gives you that behaviour with `DEFERRABLE INITIALLY IMMEDIATE`.

### Costs and caveats
- An error at `COMMIT` is unusual for application code; some frameworks report it confusingly. Prefer `INITIALLY IMMEDIATE` and `SET CONSTRAINTS name DEFERRED` only in the transactions that need it.
- Deferred checks are queued until commit; a bulk load with millions of deferred FK checks uses memory and does all its checking at the end.
- A deferrable unique or exclusion constraint can't be an `ON CONFLICT` arbiter, and a foreign key can't reference the columns of a deferrable unique constraint.
- `SET CONSTRAINTS ALL IMMEDIATE` inside the transaction runs the pending checks right away. `check.sql` uses it to prove the deferred FK is still enforced.

### Alternatives to a cycle
The team/owner cycle could also be modelled without one: `teams.owner_id` nullable plus a check in code, or a separate `team_owners(team_id PRIMARY KEY, user_id)` table. The deferred FK keeps "every team has an owner" as a hard rule, which is usually worth it.

**Drill:** add `rooms(name text PRIMARY KEY, sort_order integer NOT NULL)` with a **non-deferrable** `UNIQUE (sort_order)`. In `drill.sql`, insert `('Blue', 1), ('Green', 2), ('Red', 3)` and run `UPDATE rooms SET sort_order = sort_order + 1;`: it fails. Change the constraint to `UNIQUE (sort_order) DEFERRABLE INITIALLY IMMEDIATE` and the same drill passes. Assert afterwards that `Blue` has `sort_order = 2`.

---

## 6. Generated columns

### Stored vs virtual
On Postgres 12–17, generated columns must be `STORED`: computed on every insert and update and written to disk like a normal column, so reads are free and the column can be indexed. **Postgres 18** adds `VIRTUAL` generated columns (computed when read, no storage) and makes `VIRTUAL` the default when neither keyword is given.

### Rules
- The expression may only use **immutable** functions and columns of the **same row**. No `now()`, no subqueries, no other tables, no other generated columns.
- You can't write to it. `INSERT` or `UPDATE` with a value other than `DEFAULT` fails with `428C9 generated_always`.
- Adding a stored generated column to an existing table rewrites the whole table under an `ACCESS EXCLUSIVE` lock (lesson 007).

### The immutability trap with time zones
`lower(during)::date` looks harmless, but converting a `timestamptz` to a `date` depends on the session's `TimeZone` setting, so it is only *stable*, and Postgres rejects it with `generation expression is not immutable`. Pin the zone explicitly:

```sql
starts_on date GENERATED ALWAYS AS ((lower(during) AT TIME ZONE 'UTC')::date) STORED
```

Decide which zone "the day" means for your business (often the room's or the customer's zone, not UTC). If it differs per row, store the zone in a column and compute the date in a query instead.

### Generated column, view, or trigger?

| Need | Use |
|---|---|
| derived from the same row, read often, maybe indexed | stored generated column |
| cheap to compute, read rarely | compute in the query or a view |
| depends on other rows or tables | trigger, or a view with a join |
| depends on time ("is it overdue?") | compute at query time: stored values go stale |

An expression index on the same expression is another option when you only need to *search* by the derived value.

**Drill:** add `starts_on date GENERATED ALWAYS AS (...) STORED` to `bookings`, trying `lower(during)::date` first to see the error. In `drill.sql`, assert that the `Green` booking's `starts_on` is `'2025-01-10'`, and that `UPDATE bookings SET duration_minutes = 5` raises `generated_always`.

---

## Further reading
- [PostgreSQL: Constraints (including exclusion constraints)](https://www.postgresql.org/docs/current/ddl-constraints.html)
- [PostgreSQL: CREATE DOMAIN](https://www.postgresql.org/docs/current/sql-createdomain.html)
- [PostgreSQL: Range types](https://www.postgresql.org/docs/current/rangetypes.html)
- [PostgreSQL: Generated columns](https://www.postgresql.org/docs/current/ddl-generated-columns.html)
- [PostgreSQL: SET CONSTRAINTS](https://www.postgresql.org/docs/current/sql-set-constraints.html)
- [PostgreSQL: INSERT ... ON CONFLICT](https://www.postgresql.org/docs/current/sql-insert.html#SQL-ON-CONFLICT)
- [PostgreSQL: Partial indexes](https://www.postgresql.org/docs/current/indexes-partial.html)
- [PostgreSQL: btree_gist](https://www.postgresql.org/docs/current/btree-gist.html)
- [PostgreSQL: Error codes](https://www.postgresql.org/docs/current/errcodes-appendix.html)

Back to [the lesson](README.md).
