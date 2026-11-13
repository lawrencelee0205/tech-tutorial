# 007 · Schema migrations

> Track: `databases` · Level: intermediate · Time: ~30 min

## Why it matters (2 min)
The riskiest SQL most teams run is not a query but an `ALTER TABLE` on a big, busy table. A migration that took 50 ms on staging can lock production for minutes, or rewrite 200M rows while every request times out. Migration tools generate the DDL, but they don't know your table size, your traffic or which old app version is still running. Choosing a safe sequence of steps is your decision.

## Core concepts (8–10 min)

**Two rules for every migration on a live table:**
1. **Never hold a strong lock for long.** Most `ALTER TABLE` forms need `ACCESS EXCLUSIVE`, which blocks reads too. Fine if it's instant; an outage if it scans or rewrites the table, or if it waits in the lock queue behind a long transaction (lesson 006). Always `SET lock_timeout = '3s'` and retry, rather than queueing.
2. **Old and new app versions run at the same time** during a deploy. Every intermediate schema must work with both.

**Expand / contract.** Break a breaking change into compatible steps. Renaming `fullname` → `display_name`:

```
1 expand    add display_name (nullable)          app v1 writes fullname
2 sync      trigger, or app v2 writes both       app v2 writes both, reads fullname
3 backfill  copy old rows in small batches
4 switch    app v3 reads display_name
5 contract  app v4 stops writing fullname; later: DROP COLUMN fullname
```

**Cheap vs expensive DDL** (Postgres 11+):

| Change | Cost |
|---|---|
| `ADD COLUMN x text` (nullable) / `... DEFAULT 'const'` | instant (catalog only) |
| `ADD COLUMN ... GENERATED ... STORED`, volatile default (`DEFAULT gen_random_uuid()`), most `ALTER COLUMN TYPE` | **rewrites the table** under ACCESS EXCLUSIVE |
| `ALTER COLUMN SET NOT NULL` | full scan under ACCESS EXCLUSIVE (skipped if a valid `CHECK (x IS NOT NULL)` exists) |
| `ADD CONSTRAINT ... CHECK/FOREIGN KEY` | full scan under a strong lock; use `NOT VALID`, then `VALIDATE CONSTRAINT` (weak lock) |
| `CREATE INDEX` | blocks writes for the whole build; use `CREATE INDEX CONCURRENTLY` |

**Backfills in batches.** One `UPDATE` of 200M rows = one huge transaction: row locks held for its whole duration, a WAL burst that makes replicas lag, and all of it lost and rolled back if it fails at 95%. Walk the primary key in batches of 1k–10k rows, commit each, pause briefly, and make it rerunnable.

**`CREATE INDEX CONCURRENTLY`** doesn't block writes, but it can't run inside a transaction block, waits for every older transaction to finish, and if it fails it leaves an `INVALID` index behind (check `pg_index.indisvalid`), which you drop and rebuild.

## Hands-on (10–15 min)
`setup.sql` creates `users(id, name, email, created_at)` with 20k rows. Write the migration in `exercise/`, one file per deploy step (they run in file-name order), adding `email_normalized = lower(email)`:

1. `1-expand.sql`: `ALTER TABLE users ADD COLUMN email_normalized text;` and a trigger that fills it on `INSERT` and `UPDATE OF email`
2. `2-backfill.sql`: `PROCEDURE backfill_email_normalized(p_batch_size integer)` that commits after each batch, then `CALL backfill_email_normalized(1000);`
3. `3-index.sql`: unique index `users_email_normalized_idx` on `users (email_normalized)`, built `CONCURRENTLY`
4. `4-contract.sql`: `CHECK` constraint `users_email_normalized_not_null` added `NOT VALID`, then validated

```bash
cd tracks/databases
./check.sh 2-intermediate/007-schema-migrations
```

Done = `PASS`. The check verifies that new writes are filled in by the trigger, that every row matches, that the backfill really ran as many small transactions (by counting distinct `xmin` values, see lesson 011), that the index is valid and unique, and that NULLs are rejected.

Tip: if `./check.sh` seems to hang at the index step, a psql session you left open in a transaction is blocking `CONCURRENTLY`. Close it.

## Check yourself
1. Why add the column, trigger and backfill as separate steps instead of `ADD COLUMN email_normalized text GENERATED ALWAYS AS (lower(email)) STORED`?
2. `CREATE INDEX CONCURRENTLY` failed halfway because of a duplicate. What state is the table in, and what do you do?
3. A teammate's migration is `ALTER TABLE orders ADD COLUMN note text;` on `orders`, your busiest table. It's instant, so what can still go wrong?

<details>
<summary>Answers</summary>

1. A stored generated column rewrites every row while holding `ACCESS EXCLUSIVE`: no reads or writes for the whole rewrite. The expand/backfill route only takes brief locks, and each step can be paused, monitored and resumed.
2. The index exists but is marked `INVALID`: it's not used for queries, but writes still maintain it. Fix the duplicates, `DROP INDEX CONCURRENTLY users_email_normalized_idx`, and build it again.
3. It still needs `ACCESS EXCLUSIVE` for a moment. If a long-running transaction or report holds a lock on `orders`, the `ALTER` waits, and every query on `orders` queues behind it, so the site goes down for as long as that report runs. Use `SET lock_timeout = '3s'` and retry.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (locks and lock_timeout, expand and contract, cheap and expensive DDL, batched backfills, CREATE INDEX CONCURRENTLY), each with a drill
- [PostgreSQL: ALTER TABLE (notes on locks and rewrites)](https://www.postgresql.org/docs/current/sql-altertable.html)
- [PostgreSQL: building indexes concurrently](https://www.postgresql.org/docs/current/sql-createindex.html#SQL-CREATEINDEX-CONCURRENTLY)
- [Strong Migrations: a checklist of dangerous operations](https://github.com/ankane/strong_migrations)

## Next
→ [008 · Query tuning](../008-query-tuning/)
