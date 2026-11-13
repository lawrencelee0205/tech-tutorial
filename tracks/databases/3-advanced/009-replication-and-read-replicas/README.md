# 009 · Replication and read replicas

> Track: `databases` · Level: advanced · Time: ~30 min

## Why it matters (2 min)
Replicas give you failover and read scaling, and they bring a new class of bugs: "I saved my profile and the page still shows the old name", a replica hours behind because of one long query, a disk filled by WAL kept for a replica that no longer exists. Turning on replication is configuration. Deciding which reads may be stale, how stale, and what happens when the replica falls behind is application design, and that's yours.

## Core concepts (8–10 min)

**WAL is the source of truth.** Every change is first written to the write-ahead log (lesson 011). A position in it is an **LSN**, like `0/3A4B5C8`: a 64-bit byte offset printed as two hex halves. Lag in bytes = `pg_wal_lsn_diff(lsn_a, lsn_b)`.

**Two kinds of replication:**

| | Physical (streaming) | Logical |
|---|---|---|
| Ships | WAL bytes, replayed block by block | row changes (INSERT/UPDATE/DELETE) decoded from WAL |
| Replica is | an exact read-only copy of the whole cluster | a normal, writable database |
| Granularity | everything | chosen tables, columns (PG15+), rows (`WHERE`) |
| Use for | HA failover, read replicas | migrations/upgrades across versions, feeding analytics, CDC |
| Setup | `pg_basebackup -R` | `CREATE PUBLICATION` / `CREATE SUBSCRIPTION` |

**Sync vs async.** Default is async: `COMMIT` returns once the primary has the data, so a primary crash can lose the last few transactions. `synchronous_commit = on` + `synchronous_standby_names` waits for a replica: no loss, but every commit pays a network round trip, and a dead sync replica blocks writes.

**Replication lag** is normal (milliseconds), and sometimes huge: a long query on the replica can pause replay, or a big backfill floods the WAL. Measure it on the primary:

```sql
SELECT application_name, state, replay_lag,
       pg_wal_lsn_diff(pg_current_wal_lsn(), replay_lsn) AS lag_bytes
FROM pg_stat_replication;
```

**Read-your-writes.** After a user writes, remember the primary's LSN (`SELECT pg_current_wal_lsn()` after commit) in their session. Route their reads to a replica only if `pg_last_wal_replay_lsn()` on that replica is at or past it; otherwise read from the primary. Simpler options: pin a user to the primary for N seconds after a write, or always read "my own data" from the primary.

**Replication slots** make the primary keep WAL until a consumer has it. A replica or CDC tool that disappears without dropping its slot makes WAL pile up until the disk is full. Monitor `pg_replication_slots` (`active`, and retained WAL via `pg_wal_lsn_diff(pg_current_wal_lsn(), restart_lsn)`), and set `max_slot_wal_keep_size`.

## Hands-on (10–15 min)
**Part 1, auto-checked (single server).** In `exercise/replication.sql` write:

- `replication_lag_bytes(p_primary_lsn pg_lsn, p_replica_lsn pg_lsn) RETURNS numeric`
- `route_read(p_last_write_lsn pg_lsn, p_replica_replay_lsn pg_lsn, p_replica_lag interval, p_max_lag interval) RETURNS text`: `'replica'` only if the replica is reachable (non-NULL replay LSN and lag), lag ≤ `p_max_lag`, and it has replayed the user's last write (or there is none); otherwise `'primary'`
- publication `analytics_pub` on `orders(id, customer_email, status, total_cents, created_at)` that replicates every column **except** `customer_email`

```bash
cd tracks/databases
./check.sh 3-advanced/009-replication-and-read-replicas
```

Done = `PASS`. A `WARNING: wal_level is insufficient to publish logical changes` is expected: the lesson database isn't configured for logical replication, but the publication's definition is still checked.

**Part 2, optional: a real replica (10 min).** `replica-demo/` contains a separate two-container setup: a primary and a streaming replica, cloned with `pg_basebackup`.

```bash
cd tracks/databases/3-advanced/009-replication-and-read-replicas/replica-demo
docker compose up -d                                   # first start takes ~20 s
docker compose exec primary psql -U learn -d learn     # terminal P
docker compose exec replica psql -U learn -d learn     # terminal R
```

1. P: `CREATE TABLE notes (id int PRIMARY KEY, body text); INSERT INTO notes VALUES (1, 'hello');`
2. R: `SELECT * FROM notes;` (already there) and `INSERT INTO notes VALUES (2, 'x');` (fails: read-only)
3. R: `SELECT pg_is_in_recovery(), pg_last_wal_replay_lsn();`
4. P: `SELECT * FROM pg_stat_replication;` and `SELECT * FROM pg_replication_slots;`
5. Simulate lag. R: `SELECT pg_wal_replay_pause();` P: `INSERT INTO notes VALUES (2, 'written during lag');` R: `SELECT * FROM notes;` (row 2 missing). P: run the lag query from Core concepts. R: `SELECT pg_wal_replay_resume();` and query again.
6. Clean up: `docker compose down -v`.

## Check yourself
1. A user updates their address and the confirmation page shows the old one. Name two fixes.
2. Why does `route_read` send traffic to the primary when it can't tell how far behind the replica is?
3. Your primary's disk is 95% full of WAL, but write traffic is normal. What do you check first?

<details>
<summary>Answers</summary>

1. Track the user's last-write LSN and only read from a replica that has replayed it; or read from the primary for a few seconds after a write (or always, for the user's own data); or render the confirmation from the data you just wrote rather than re-reading it.
2. A stale read is a correctness bug that is hard to notice; an extra read on the primary is only a capacity cost. When unsure, fail towards correct. (If the primary can't take the load, that's a capacity problem to solve separately.)
3. `pg_replication_slots`: an inactive slot (a dead replica or a stopped CDC consumer) holds back WAL removal. Drop it if it's abandoned, and set `max_slot_wal_keep_size` so it can't happen again. Also check `archive_command` failures (`pg_stat_archiver`).

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (WAL and LSNs, physical and logical replication, sync and async commit, replication lag, read-your-writes, replication slots), each with a drill
- [PostgreSQL: log-shipping standby servers / streaming replication](https://www.postgresql.org/docs/current/warm-standby.html)
- [PostgreSQL: logical replication (column lists, row filters)](https://www.postgresql.org/docs/current/logical-replication.html)
- [PostgreSQL: monitoring replication (pg_stat_replication)](https://www.postgresql.org/docs/current/monitoring-stats.html#MONITORING-PG-STAT-REPLICATION-VIEW)

## Next
→ [010 · Partitioning](../010-partitioning/)
