# 004 · Constraints and data integrity

> Track: `databases` · Level: beginner · Time: ~30 min

## Why it matters (2 min)
Lesson 001 covered the basics (`NOT NULL`, `UNIQUE`, `CHECK`, foreign keys). Real rules are often harder: "no double-booked rooms", "email unique, except for deleted accounts", "a team always has an owner". Checking these in application code fails under concurrency: two requests both check "is the room free?", both see yes, both insert. Recognising which rule the database can guarantee, and which constraint expresses it, is a design decision you have to make yourself.

## Core concepts (8–10 min)

| Tool | Use it for | Example |
|---|---|---|
| **Domain** | a reusable type with rules | `CREATE DOMAIN email_address AS text CHECK (VALUE ~ '...')` |
| **Partial / expression unique index** | uniqueness with conditions | `CREATE UNIQUE INDEX ON users (lower(email)) WHERE deleted_at IS NULL` |
| **Exclusion constraint** | "no two rows may *overlap*" | `EXCLUDE USING gist (room WITH =, during WITH &&)` |
| **Deferrable constraint** | rules that are only true at the end of a transaction | `... REFERENCES users DEFERRABLE INITIALLY DEFERRED` |
| **Generated column** | derived values that must never drift | `duration_minutes integer GENERATED ALWAYS AS (...) STORED` |

**Exclusion constraints** generalise `UNIQUE`: instead of "no two rows are equal", it's "no two rows have operator X true for all listed columns". With ranges, `&&` means *overlaps*. `[10:00, 11:00)` includes 10:00 but not 11:00, so back-to-back bookings don't overlap. A `WHERE` clause limits the constraint to some rows (here: only confirmed bookings). Using `=` on a plain column inside a GiST index needs the `btree_gist` extension, which `setup.sql` installs.

**Why the database, not the app:**

```
request A: SELECT ... free?  -> yes
request B: SELECT ... free?  -> yes
request A: INSERT booking    -> ok
request B: INSERT booking    -> ok     <- double booking, unless a constraint stops it
```

The constraint is checked by the database, so the second insert fails (or waits for the first transaction, then fails) no matter how the requests interleave.

**Deferrable foreign keys.** Normally every constraint is checked after each statement. `DEFERRABLE INITIALLY DEFERRED` postpones the check to `COMMIT`. You need this for cycles (a team needs an owner, the owner needs a team) and for bulk loads in any order. It's still enforced: a commit with a missing owner fails. `SET CONSTRAINTS ALL IMMEDIATE` forces the check early.

**Generated columns** are computed by the database on every insert/update; nobody can write a wrong value. They must use only immutable expressions of the same row (no `now()`, no other tables).

## Hands-on (10–15 min)
In `exercise/schema.sql`, build the schema described in the TODOs. Names the check depends on:

- domain `email_address`
- `teams(id, name, owner_id)` with `owner_id` → `users`, `DEFERRABLE INITIALLY DEFERRED`
- `users(id, team_id, email, deleted_at)`: `team_id` → `teams`, `email` of type `email_address`, unique on `lower(email)` among rows `WHERE deleted_at IS NULL`
- `bookings(id, room, user_id, during, status, duration_minutes)`: `during tstzrange`, `status` `'confirmed'` (default) or `'cancelled'`, no overlapping confirmed bookings per room, `duration_minutes` generated

Use `bigint GENERATED ALWAYS AS IDENTITY` primary keys as in lesson 001 (the check inserts a few explicit ids with `OVERRIDING SYSTEM VALUE`).

```bash
cd tracks/databases
./check.sh 1-beginner/004-constraints-and-data-integrity
```

Done = `PASS`.

## Check yourself
1. Why can't a `CHECK` constraint prevent double bookings?
2. A plain `UNIQUE (email)` is on `users`, which uses soft deletes. What two problems does that cause?
3. When would you *not* use a generated column for a derived value?

<details>
<summary>Answers</summary>

1. A `CHECK` only sees the one row being written. Overlap is a rule between rows, so it needs a unique/exclusion constraint, which is backed by an index that can find conflicting rows.
2. Case variants (`Ada@x.com` vs `ada@x.com`) are allowed as different users, and a user who deleted their account can never sign up again with the same email. A partial index on `lower(email) WHERE deleted_at IS NULL` fixes both.
3. When it depends on other rows/tables or on time (`now()`), when it's expensive and rarely read (then compute it in the query or a view), or when adding it to a huge existing table would rewrite the whole table under a heavy lock (see 007).

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (why the database, domains, partial and expression unique indexes, exclusion constraints, deferrable constraints, generated columns), each with a drill
- [PostgreSQL: exclusion constraints](https://www.postgresql.org/docs/current/ddl-constraints.html#DDL-CONSTRAINTS-EXCLUSION)
- [PostgreSQL: range types](https://www.postgresql.org/docs/current/rangetypes.html)
- [PostgreSQL: generated columns](https://www.postgresql.org/docs/current/ddl-generated-columns.html)

## Next
→ [005 · Transactions and isolation](../../2-intermediate/005-transactions-and-isolation/)
