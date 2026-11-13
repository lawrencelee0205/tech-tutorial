# 009 · Deep dive: Replication and read replicas

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small extension of `exercise/replication.sql`. `./check.sh 3-advanced/009-replication-and-read-replicas` must still print `PASS`, and most drills add a few assertions in a scratch file `drill.sql` that you run right after the check. Two drills use the optional two-server setup in `replica-demo/` (Part 2 of the lesson).

How to run a drill (from `tracks/databases`, Postgres 17 as in the track README):

```bash
./check.sh 3-advanced/009-replication-and-read-replicas \
  && docker compose exec -T db psql -U learn -d learn -v ON_ERROR_STOP=1 < drill.sql
```

`check.sh` leaves the `lesson` schema loaded, so start `drill.sql` with `SET search_path TO lesson;`. After the check, `orders` has 3 rows and `analytics_pub` exists. Publications and replication slots belong to the whole database or server, not to the `lesson` schema, so a drill that creates one must drop it again, at the start (in case a previous run failed) and at the end. Drill assertions use the same style as `check.sql`: a `DO` block that raises `FAIL: ...`. Keep `drill.sql` out of git.

Contents:
1. [WAL and LSNs](#1-wal-and-lsns)
2. [Physical and logical replication](#2-physical-and-logical-replication)
3. [Synchronous and asynchronous commit](#3-synchronous-and-asynchronous-commit)
4. [Replication lag](#4-replication-lag)
5. [Read-your-writes](#5-read-your-writes)
6. [Replication slots](#6-replication-slots)

---

## 1. WAL and LSNs

### The log is the database's history
Every change is described in a WAL record before the data file is changed (lesson 011). Records are appended to one ever-growing logical stream. An **LSN** (log sequence number) is a byte position in that stream, a 64-bit number shown as two 32-bit hex halves: `16/B374D848` means `0x16B374D848`.

The `pg_lsn` type compares and subtracts LSNs correctly:

```sql
SELECT '1/0'::pg_lsn - '0/FF000000'::pg_lsn;          -- 16777216 (numeric, bytes)
SELECT pg_wal_lsn_diff('1/0', '0/FF000000');           -- the same
SELECT '0/3000000'::pg_lsn + 1024;                     -- pg_lsn + numeric, Postgres 14+
```

Comparing LSNs as text gets it wrong (`'0/A0' > '0/100'` as text, but not as positions).

### Which "current" LSN?
| Function | Position | Where |
|---|---|---|
| `pg_current_wal_insert_lsn()` | last record inserted into WAL buffers | primary |
| `pg_current_wal_lsn()` | written out to the OS | primary |
| `pg_current_wal_flush_lsn()` | flushed to durable storage | primary |
| `pg_last_wal_receive_lsn()` | received and flushed by the standby | standby |
| `pg_last_wal_replay_lsn()` | replayed (visible to queries) on the standby | standby |

On a busy primary, insert ≥ write ≥ flush. On a standby, receive ≥ replay.

### Segments
WAL is stored in segment files in `pg_wal/`, 16 MB each by default (`wal_segment_size`, fixed at `initdb`). `pg_walfile_name(lsn)` returns the file name containing a position. The name is three 8-hex-digit parts: timeline, then the segment number split into "which 4 GB" and "which segment within it". It can't be run on a standby. Note the boundary rule: for an LSN exactly at the start of a segment, `pg_walfile_name` returns the *previous* file.

A new **timeline** starts each time a standby is promoted (or a point-in-time recovery ends). That's how WAL from the old and new history is kept apart after a failover.

**Drill:** add `wal_segment_no(p_lsn pg_lsn) RETURNS numeric` to `exercise/replication.sql`: the segment number containing `p_lsn`, computed with your `replication_lag_bytes(p_lsn, '0/0')` and `pg_size_bytes(current_setting('wal_segment_size'))` (use `floor`). In `drill.sql`, take `l := pg_current_wal_lsn()` and assert that the last 8 characters of `pg_walfile_name(l)` equal `upper(lpad(to_hex((wal_segment_no(l) % 256)::bigint), 8, '0'))` (256 segments of 16 MB per 4 GB). If the assertion fails only when `l` is exactly at a segment start, you've met the boundary rule.

---

## 2. Physical and logical replication

### Physical (streaming)
The standby receives WAL bytes and replays them block by block. It's an exact copy of the whole cluster: all databases, indexes, bloat included.
- Same major version and platform on both sides. It can't be used to upgrade.
- The standby is read-only (`hot_standby = on`, the default, allows queries).
- Queries on the standby can conflict with replay: if replay must remove row versions a standby query still needs, it waits up to `max_standby_streaming_delay` (default 30 s), then cancels the query. `hot_standby_feedback = on` avoids that by telling the primary to keep those versions, which moves the bloat to the primary.

### Logical
The primary decodes WAL into row changes (`wal_level = logical`) and sends them for the tables in a **publication**. A **subscription** on another server applies them like normal `INSERT`/`UPDATE`/`DELETE`s.

```sql
-- publisher
CREATE PUBLICATION pub FOR TABLE orders (id, status, total_cents) WHERE (status <> 'draft');
-- subscriber (the table must already exist there)
CREATE SUBSCRIPTION sub CONNECTION 'host=... dbname=...' PUBLICATION pub;
```

What it doesn't do, and you must plan for:
- **DDL is not replicated.** Apply schema changes on the subscriber first (for added columns), or replication stops on the first row it can't apply.
- **Sequences are not replicated** (Postgres 17, which this track uses). After a migration cut-over, set sequences on the new server above the old values.
- **Conflicts stop it.** A unique violation on the subscriber halts that subscription until you fix the data.
- **Updates and deletes need a replica identity**: by default the primary key. Without one, publishing updates or deletes fails at `UPDATE`/`DELETE` time. `REPLICA IDENTITY FULL` works but sends whole old rows.

### Column lists and row filters (Postgres 15+)
If a publication publishes `UPDATE` or `DELETE` (the default publishes all four of insert, update, delete, truncate):
- a **column list** must include the replica identity columns;
- a **row filter** may only reference replica identity columns.

Breaking these rules isn't caught by `CREATE PUBLICATION`; the `UPDATE` or `DELETE` on the table fails later. A publication with `WITH (publish = 'insert')` has neither restriction.

### Newer features
Postgres 16 allows logical decoding on a standby. Postgres 17 adds failover slots (a logical slot synchronized to the standby, so CDC continues after a failover) and `pg_createsubscriber`, which converts a physical standby into a logical subscriber.

**Drill:** in `exercise/replication.sql`, add a second publication `paid_orders_pub` for `orders (id, total_cents, created_at)` with the row filter `WHERE (status = 'paid')` and `WITH (publish = 'insert')`. Put `DROP PUBLICATION IF EXISTS paid_orders_pub;` before it. In `drill.sql`, assert from `pg_publication_tables` that its `attnames` doesn't contain `customer_email` or `status`, and that `rowfilter` is not NULL. Then try what happens without `publish = 'insert'`: recreate it that way in a psql session and run `UPDATE orders SET total_cents = total_cents WHERE id = 1;`. It should fail, naming the row filter and the replica identity. Drop the publication when done.

---

## 3. Synchronous and asynchronous commit

### What COMMIT waits for
`synchronous_commit` decides when `COMMIT` returns. With a synchronous standby configured:

| Value | COMMIT returns after | Lost on primary crash? | Visible on standby at return? |
|---|---|---|---|
| `off` | WAL inserted (flushed within ~3 × `wal_writer_delay`) | recent commits can be lost | no |
| `local` | WAL flushed on the primary | no, unless the primary's disk is lost | no |
| `remote_write` | standby has written it (OS cache) | only if both servers crash together | no |
| `on` (default) | standby has flushed it to disk | no | not necessarily |
| `remote_apply` | standby has replayed it | no | **yes** |

Without a synchronous standby (`synchronous_standby_names` empty, the default), every value except `off` behaves like `local`.

`synchronous_commit` can be set per transaction (`SET LOCAL synchronous_commit = off`), so you can pay for safety only where it matters: payments on, click tracking off.

### Choosing standbys
```
synchronous_standby_names = 'FIRST 1 (replica_a, replica_b)'   -- priority: a, else b
synchronous_standby_names = 'ANY 2 (r1, r2, r3)'               -- quorum: any 2 of 3
synchronous_standby_names = '*'                                -- any one standby
```

The names are the standbys' `application_name`.

### The availability trade-off
With one synchronous standby and no spare, the standby going down **blocks every commit** on the primary. Commits don't fail; they wait. If a client cancels the wait, Postgres warns that the transaction has already committed locally but might not have been replicated. Run at least two candidates (`ANY 1 (a, b)`), or accept async plus the risk of losing the last moments of data on failover.

`remote_apply` gives read-your-writes on that standby for free, at the cost of waiting for replay on every commit.

**Drill:** in `replica-demo/` (lesson Part 2). P: `ALTER SYSTEM SET synchronous_standby_names = '*'; SELECT pg_reload_conf();`, then check `SELECT application_name, sync_state FROM pg_stat_replication;` shows `sync`. R: `SELECT pg_wal_replay_pause();`. P: `SET synchronous_commit = on; INSERT INTO notes VALUES (10, 'on');` returns at once, because the standby still receives and flushes WAL while replay is paused. P: `SET synchronous_commit = remote_apply; INSERT INTO notes VALUES (11, 'apply');` hangs. R: `SELECT pg_wal_replay_resume();` and watch P return. Finally `docker compose stop replica` and try one more insert on P with `on`: it hangs until you start the replica again (`docker compose start replica`). Undo with `ALTER SYSTEM RESET synchronous_standby_names; SELECT pg_reload_conf();`.

---

## 4. Replication lag

### Three lags, measured on the primary
`pg_stat_replication` has one row per connected standby:

| Column | Meaning |
|---|---|
| `sent_lsn`, `write_lsn`, `flush_lsn`, `replay_lsn` | how far the standby has got at each stage |
| `write_lag`, `flush_lag`, `replay_lag` | time between a local flush and the standby reporting that stage (Postgres 10+) |
| `sync_state` | `async`, `sync`, `potential` or `quorum` |
| `reply_time` | last message from the standby (Postgres 12+) |

Bytes and time answer different questions. Bytes say how much work is queued. Time says how stale a read is. Alert on both.

On the standby itself, `now() - pg_last_xact_replay_timestamp()` is common but misleading: when the primary is idle, there's nothing to replay, and this number grows even though the standby is fully caught up.

### Why lag spikes
- **Big writes**: a mass `UPDATE`, `CREATE INDEX`, `VACUUM FULL` or a bulk load produces WAL faster than one replay process applies it (replay is single-threaded for most work). Lesson 007's batched backfill exists partly for this.
- **Replay conflicts**: a long query on the standby pauses replay for up to `max_standby_streaming_delay`. `pg_stat_database_conflicts` counts cancelled queries on the standby.
- **Network or disk** on the standby.
- **Locks on the standby**: replaying an `ACCESS EXCLUSIVE` lock waits for standby queries on that table.

### Bounding staleness in the app
A replica that is 30 s behind is still "up". Your router should treat "too far behind" like "down", which is what `route_read`'s `p_max_lag` does. Unknown lag counts as too much.

**Drill:** add a view `replica_health (application_name, state, sync_state, lag_bytes, replay_lag)` to `exercise/replication.sql`, over `pg_stat_replication`, where `lag_bytes` uses your `replication_lag_bytes(pg_current_wal_lsn(), replay_lsn)`. In `drill.sql`, assert it exists and returns 0 rows on the lesson server, which has no standbys. Then create the function and the view on `replica-demo/`'s primary, pause replay on R, insert 10,000 rows on P (`INSERT INTO notes SELECT g, 'x' FROM generate_series(100, 10099) g;`), and watch `lag_bytes` grow and fall back to 0 after `pg_wal_replay_resume()`.

---

## 5. Read-your-writes

### The problem is per user
Most pages tolerate a second of staleness. The one that doesn't is the page right after the user's own write: "I saved and it's gone". So the guarantee you usually need is narrow: *a user sees their own writes*.

### Ways to provide it

| Approach | How | Cost |
|---|---|---|
| Render from the write | show the data you just wrote instead of re-reading | none; often the simplest |
| Primary for my own data | profile and settings pages always read from the primary | more primary load |
| Sticky window | after a write, route the user to the primary for N seconds | N must exceed the worst lag |
| LSN token | store the commit LSN in the session; use a replica only once it has replayed it | one extra query per write, one per routing decision |
| `remote_apply` | every commit waits for replay on a sync standby | slower writes for everybody |

### The LSN token in practice
1. After `COMMIT`, run `SELECT pg_current_wal_lsn()` on the same connection and store the result in the user's session or a cookie.
2. Before a read, the router compares it with each replica's `pg_last_wal_replay_lsn()`, polled every few hundred ms and cached, not queried per request.
3. Expire the token after a minute or so. After a failover, the new primary may never reach LSNs that only existed on the old one; without expiry that user would be pinned to the primary forever.

### Other guarantees you may hit
- **Monotonic reads**: two replicas at different positions. A user whose requests alternate between them sees data appear and disappear. Pin a session to one replica.
- **Other users' writes**: seeing someone else's comment one second late is usually fine. Decide explicitly which pages need fresher reads.

**Drill:** in `drill.sql`, create a table `replica_status (name text PRIMARY KEY, replay_lsn pg_lsn, lag interval)` with three rows: `r1` at `'0/5000000'` and 1 s lag, `r2` at `'0/7000000'` and 2 s, `r3` with NULLs. Then add a function `pick_replica(p_last_write_lsn pg_lsn, p_max_lag interval) RETURNS text` to `exercise/replication.sql` that returns the name of the eligible replica (by your `route_read`) with the highest `replay_lsn`, or `'primary'` if none is eligible. It must read from `replica_status`, so define it with `LANGUAGE plpgsql`: a `LANGUAGE sql` function body is checked when it's created, and the table doesn't exist yet when the check runs. In `drill.sql`, assert: `pick_replica(NULL, '5s')` = `r2`; `pick_replica('0/6000000', '5s')` = `r2`; `pick_replica('0/8000000', '5s')` = `primary`; `pick_replica(NULL, '1500ms')` = `r1`.

---

## 6. Replication slots

### What a slot guarantees
A slot records how far one consumer has got, and the primary keeps all WAL (and, for logical slots, the catalog row versions) that consumer still needs, even if the consumer is disconnected for days.

```sql
SELECT slot_name, slot_type, active, wal_status,
       pg_size_pretty(pg_wal_lsn_diff(pg_current_wal_lsn(), restart_lsn)) AS retained
FROM pg_replication_slots;
```

| Column | Meaning |
|---|---|
| `restart_lsn` | oldest WAL the slot still needs |
| `confirmed_flush_lsn` | logical slots: how far the consumer has confirmed |
| `active` | a consumer is connected right now |
| `wal_status` (Postgres 13+) | `reserved`, `extended`, `unreserved` (about to be lost) or `lost` |
| `xmin`, `catalog_xmin` | row versions vacuum must keep for this slot (lesson 011) |
| `inactive_since` (Postgres 17+) | when the consumer disconnected |

### Failure modes
- **The disk fills up.** A slot whose consumer is gone retains WAL until the disk is full and the primary stops. Set `max_slot_wal_keep_size` (Postgres 13+): past that size the slot is invalidated (`wal_status = 'lost'`), and the consumer must be rebuilt, which is better than an outage.
- **Vacuum stalls.** A logical slot holds `catalog_xmin`, and a physical slot with `hot_standby_feedback` holds `xmin`. Both stop vacuum from removing old row versions.
- **Forgotten slots after experiments.** A slot created "just to try" retains WAL forever. Always drop it.

Postgres 18 adds `idle_replication_slot_timeout`, which invalidates slots that have been inactive for too long.

### Without a slot
A standby without a slot relies on `wal_keep_size` or a WAL archive. If it falls behind further than that, the WAL it needs is gone, and it must be re-cloned. Slots trade that risk for the disk-full risk above. `max_slot_wal_keep_size` lets you cap it.

**Drill:** in `drill.sql`: start with `SELECT pg_drop_replication_slot(slot_name) FROM pg_replication_slots WHERE slot_name = 'drill_slot';`, then `SELECT pg_create_physical_replication_slot('drill_slot', true);` (`true` reserves WAL immediately). Insert 1,000 rows into a scratch table, then assert in a `DO` block that the slot is `active = false`, `wal_status = 'reserved'`, and that `replication_lag_bytes(pg_current_wal_lsn(), restart_lsn)` is greater than 0: the server is now keeping WAL for a consumer that will never come. End the file by dropping the slot again, and check `pg_replication_slots` is empty afterwards. Leaving it would keep WAL on your laptop's disk forever.

---

## Further reading
- [PostgreSQL: log-shipping standby servers and streaming replication](https://www.postgresql.org/docs/current/warm-standby.html)
- [PostgreSQL: hot standby (query conflicts)](https://www.postgresql.org/docs/current/hot-standby.html)
- [PostgreSQL: logical replication](https://www.postgresql.org/docs/current/logical-replication.html)
- [PostgreSQL: replication settings (synchronous_commit, slots)](https://www.postgresql.org/docs/current/runtime-config-replication.html)
- [PostgreSQL: WAL functions and pg_lsn](https://www.postgresql.org/docs/current/functions-admin.html)
- [PostgreSQL: pg_stat_replication](https://www.postgresql.org/docs/current/monitoring-stats.html#MONITORING-PG-STAT-REPLICATION-VIEW)

Back to [the lesson](README.md).
