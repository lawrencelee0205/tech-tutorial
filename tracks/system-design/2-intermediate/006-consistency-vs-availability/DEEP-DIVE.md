# 006 · Deep dive: Consistency vs availability

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a short written design or calculation extending `exercise/worksheet.md` (the three-region key-value store, the lagging Postgres replica, the C-or-A choices, the stale document title). Each drill has a **Check** block with expected answers and criteria.

Round-trip times are **approximate** and reuse the worksheet's values: us-east ↔ us-west ~70 ms, us-east ↔ eu-west ~80 ms, within a region ~1 ms. Assume us-west ↔ eu-west ~140 ms where needed. SQL is PostgreSQL.

Contents:
1. [CAP, precisely](#1-cap-precisely)
2. [PACELC: the everyday trade-off](#2-pacelc-the-everyday-trade-off)
3. [Synchronous and asynchronous replication](#3-synchronous-and-asynchronous-replication)
4. [Replication-lag anomalies and their fixes](#4-replication-lag-anomalies-and-their-fixes)
5. [Quorums](#5-quorums)
6. [Mixing consistency levels in one product](#6-mixing-consistency-levels-in-one-product)

---

## 1. CAP, precisely

### What the terms mean in the theorem
In Gilbert and Lynch's proof of the CAP theorem, **C** means *linearizability*: every read sees the most recent completed write, as if there were one copy. **A** means *every* request to a non-failed node gets a non-error response. **P** is a network partition: messages between some nodes are lost.

Those definitions are stricter than everyday use. Most real systems are neither fully "C" nor fully "A" in that sense. That's why Kleppmann argues against labelling databases "CP" or "AP" at all: describe what each operation does during a partition instead.

### What a partition looks like in practice
Not only a cut cable. A long garbage-collection pause, an overloaded switch or a misconfigured firewall looks the same to the other nodes: messages stop arriving. A node can't tell "the other side is dead" from "the other side is slow or unreachable".

### Split brain and fencing
The dangerous failure for a consistent system is **two leaders**. A primary/standby pair with automatic failover, cut off from each other, may both decide they are the primary. Defences:
- **Majority (quorum) election**: a leader needs votes from a majority, so only one side of a partition can elect one. Raft and Paxos work this way, and it's why clusters have an odd number of nodes (3, 5).
- **Fencing tokens**: every new leader gets a higher epoch number, and storage rejects writes carrying an older one, so a deposed leader that wakes up can't do damage.

**Drill:** use the worksheet's three-replica store (us-east, us-west, eu-west). A partition cuts **eu-west** off from both US regions for 10 minutes. European users are served by a coordinator in eu-west. (a) With **W = 2, R = 2**, what do European users see for reads and writes, and what do US users see? (b) With **W = 1, R = 1**, what changes, and what happens when the partition heals? (c) The team instead runs a primary in us-east and a standby in eu-west with automatic failover and no third node. What can go wrong during this partition?

<details>
<summary>Check</summary>

- (a) eu-west alone can't gather 2 replicas: European reads and writes **fail** (or time out). US users have 2 replicas and keep working normally. Consistent, not available in Europe.
- (b) Both sides accept reads and writes. Reads may be stale, and the same key can be written on both sides. On healing, the conflicting versions must be reconciled (last-write-wins drops one; or keep both and merge). Available, not consistent.
- (c) Split brain: the standby can't reach the primary, promotes itself, and both accept writes. Fix: a third voter (witness) so promotion needs a majority, plus fencing of the old primary.

</details>

---

## 2. PACELC: the everyday trade-off

### Latency is the price paid every day
Partitions are rare. The latency of waiting for remote replicas is paid on **every** write (and on some reads) when the system is consistent across regions. PACELC (from Daniel Abadi) names this "else: latency vs consistency".

### How consensus databases spend latency
In a Raft-based database (for example, etcd, CockroachDB, or the replication layer of many distributed SQL systems), a write commits when a **majority** of replicas have it. The leader counts itself, so with 3 replicas it needs one more ack: the commit latency is the RTT to the **nearest** follower. A client far from the leader also pays its own round trip to the leader. Google Spanner adds a short "commit wait" based on its clock uncertainty (TrueTime) to order transactions globally.

### Ways to buy latency back
- Put the leader (or the leaseholder for a range of keys) near the users who write that data most.
- Serve reads from a local replica when slightly stale reads are acceptable ("bounded staleness" or "follower reads", offered by several distributed databases).
- Keep data that doesn't need global consistency in regional databases.

**Drill:** a Raft-replicated database has 3 replicas in **us-east (leader)**, **us-west** and **eu-west**. (a) What is the commit latency for a write from a client in us-east? (b) From a client in eu-west (the client must reach the leader first)? (c) Moving the leader to eu-west: what are the new latencies for clients in eu-west and us-east? (d) Compare both with a single-region Postgres primary with async replicas, and say what that one gives up.

<details>
<summary>Check</summary>

- (a) Leader + nearest follower (us-west, 70 ms): ~**70 ms** (plus ~1 ms client hop).
- (b) 80 ms to reach the leader + 70 ms commit = **~150 ms**.
- (c) Leader in eu-west: nearest follower is us-east at 80 ms. eu-west client: ~**80 ms**. us-east client: 80 (to leader) + 80 = **~160 ms**.
- (d) Local primary: ~1 ms commits for local clients, but a regional failure can lose the last unreplicated writes, and other regions read stale data. The point: consistency across regions always costs at least one cross-region round trip per write.

</details>

---

## 3. Synchronous and asynchronous replication

### The spectrum in PostgreSQL
Postgres lets you choose per transaction how long a commit waits, through `synchronous_commit` (with `synchronous_standby_names` listing which standbys count):

| Setting | Commit returns after | Loses data if |
|---|---|---|
| `off` | local WAL written, not yet flushed | the primary crashes (recent commits lost; no corruption) |
| `local` | local WAL flushed | the primary's disk is lost before standbys catch up |
| `remote_write` | standby received the WAL and handed it to its OS | primary and standby's OS both crash |
| `on` (with sync standbys) | standby flushed the WAL to disk | both disks are lost |
| `remote_apply` | standby has replayed it, so reads there see it | as `on`; also gives read-your-writes on that standby |

Since PostgreSQL 10, `synchronous_standby_names` supports quorum commit, for example `ANY 1 (s1, s2)`: wait for any one of two standbys. A single slow or dead standby then no longer blocks every commit.

### Semi-synchronous
MySQL's semi-synchronous replication waits for at least one replica to *receive* the transaction before the commit returns, not to apply it. It's a middle ground: no loss of acknowledged writes if the primary dies, without waiting for replay.

### RPO and RTO
- **RPO** (recovery point objective): how much recent data you may lose. Async replication: seconds or more. Sync: zero.
- **RTO** (recovery time objective): how long until service resumes. Depends on failover detection and promotion, often tens of seconds to minutes.

State both per database. "We can lose up to 5 s of orders" is a business decision, not a config default.

**Drill:** a payments database runs in us-east. Each customer request does **one commit**, sequentially per connection. (a) Commit latency and maximum commits/s **per connection** with a sync standby in another us-east AZ (~1 ms RTT) vs in us-west (~70 ms)? (b) With one sync standby, what happens to writes when it goes down, and what configuration avoids that? (c) Which `synchronous_commit` setting would you use for payment rows, and which for a page-view log table on the same server?

<details>
<summary>Check</summary>

- (a) Same region: ~1–2 ms per commit (WAL flush plus one RTT), so roughly **500–1,000 commits/s** per connection. Cross-region: ~70 ms, so **~14 commits/s** per connection; you need far more concurrency for the same throughput.
- (b) Commits **block** until the standby returns or is removed from the list. Use two standbys with `ANY 1 (s1, s2)` (Postgres 10+), ideally in different AZs.
- (c) Payments: `on` (or `remote_apply` if you read from that standby right after). Page views: `local` or even `off` for those transactions, accepting the loss of the last moments of logs in a crash.

</details>

---

## 4. Replication-lag anomalies and their fixes

### The guarantees, from weak to strong
| Guarantee | Promise | Typical fix |
|---|---|---|
| Eventual consistency | replicas converge if writes stop | none needed; it's the baseline |
| Monotonic reads | you never see time go backwards | pin each user to one replica |
| Read-your-writes | you see your own writes | route to primary after a write, or LSN check |
| Consistent prefix | you see writes in the order they happened (no answer before its question) | write related data to one partition |
| Causal consistency | if A could have caused B, everyone sees A before B | track dependencies (version vectors, LSNs) |
| Linearizability | one up-to-date copy, as seen by everyone | read from the leader with a quorum or lease |

### LSN-based routing in Postgres
Every write advances the primary's write-ahead log position (LSN). A replica knows how far it has replayed:

```sql
-- on the primary, right after the user's write commits:
SELECT pg_current_wal_lsn();                       -- e.g. '0/3A1B2C8'

-- on a replica, before serving that user's read:
SELECT pg_last_wal_replay_lsn() >= '0/3A1B2C8'::pg_lsn AS caught_up;

-- monitoring: how far behind is each standby (run on the primary, Postgres 10+)
SELECT application_name, replay_lag FROM pg_stat_replication;
```

Store the LSN in the user's session (or a cookie) after each write. Reads within the next few seconds go to a replica only if it has caught up; otherwise wait briefly or use the primary.

### Gotcha: the fix fails exactly when lag is high
Time-window fixes ("primary for 5 s after a write") break during incidents, when lag is 30 s or more, which is when users are already unhappy. LSN-based routing adapts automatically. Whichever you choose, alert on replica lag and make the router fall back to the primary when lag exceeds a threshold, within the primary's spare capacity.

**Drill:** implement worksheet part 4's fix 2 as a design. (a) Write the steps for a "rename document" request and the following page load, naming where the LSN is stored and which SQL each step runs. (b) Normally **2%** of the **10,000 reads/s** come from users who wrote in the last 5 s; during an incident with 30 s lag that rises to **8%**. How many reads/s fall back to the primary in each case, assuming all of them hit a lagging replica during the incident and half do normally? (c) What does the primary need to survive the incident case?

<details>
<summary>Check</summary>

- (a) Write on the primary → `SELECT pg_current_wal_lsn()` → store it in the session. Page load: pick a replica, run `SELECT pg_last_wal_replay_lsn() >= $lsn`; if true, read there; if false, wait up to ~100 ms and retry, then read from the primary. Clear the stored LSN once a replica has caught up.
- (b) Normal: 10,000 × 2% × 50% = **100 reads/s**. Incident: 10,000 × 8% = **800 reads/s**.
- (c) Spare capacity for ~800 extra reads/s on top of its writes, or a cap that degrades gracefully (serve stale with a "changes may take a moment" notice) when the primary is too busy. Naming the capacity need is the point.

</details>

---

## 5. Quorums

### The rules again, with the latency rule
- Overlap (a read sees the latest acknowledged write): **W + R > N**.
- Write availability: up to **N − W** replicas may be down. Read availability: **N − R**.
- Latency: a quorum waits for the **W-th (or R-th) fastest** replica.

### Why "W + R > N" isn't the whole story
- **Sloppy quorums and hinted handoff** (from Amazon's Dynamo paper): when home replicas are unreachable, writes go to other nodes temporarily. Writes stay available, but a read quorum may not overlap them until the hints are handed back.
- **Concurrent writes**: two clients write the same key at once. With last-write-wins (by timestamp), one write is silently dropped, and clock skew can drop the *later* one.
- **Partial failures**: a write that reached fewer than W replicas reports failure but isn't rolled back; later reads may or may not see it.
- **Repair**: replicas that missed writes catch up through read repair (fixing stale replicas noticed during reads) and background anti-entropy. Until then, quorum overlap is doing all the work.

### Locality-aware levels
Cassandra, for example, offers `LOCAL_QUORUM` (a quorum within the coordinator's data center) alongside `QUORUM` (across all replicas) and `EACH_QUORUM`. Local quorums give low latency and consistency within a region, but not across regions.

**Drill:** the store grows to **N = 5**: 2 replicas in us-east (coordinator here, ~1 ms), 2 in us-west (~70 ms), 1 in eu-west (~80 ms). (a) Write and read latency for **W = 3, R = 3**? (b) Can W = 3, R = 3 still serve reads and writes if the whole of us-east is lost? If us-west is lost? (c) Which (W, R) with overlap gives 1 ms reads, and what does it cost writes in latency and availability?

<details>
<summary>Check</summary>

- (a) Sorted RTTs: 1, 1, 70, 70, 80. The 3rd fastest is **70 ms** for both reads and writes.
- (b) us-east lost: 3 replicas remain (2 us-west + 1 eu-west), so W = 3 and R = 3 **still work**, at ~140 ms from a coordinator in us-west (two local replicas plus eu-west). us-west lost: 3 remain (2 us-east + eu-west), **still work**, ~80 ms.
- (c) R = 2 (two us-east replicas, ~1 ms) needs W ≥ 4: writes wait for the 4th fastest, **70 ms**, and tolerate only **1** replica down, so losing a region blocks writes. Any answer showing the trade with numbers is right.

</details>

---

## 6. Mixing consistency levels in one product

### Pick per operation, not per database
A single product typically contains:
- **Invariants** that need one source of truth at the moment of decision: money movement, uniqueness, the last unit of stock. Use a single leader or consensus for *that operation*, even if everything around it is eventually consistent.
- **Aggregates** that tolerate approximation: likes, views, counters. Count locally and merge.
- **Reference data** that tolerates staleness: catalogs, profiles. Cache and replicate freely, and re-validate at the moment it matters (price at checkout).

### Tools for the eventually consistent parts
- **CRDTs** (conflict-free replicated data types): data structures whose concurrent updates always merge to the same result. A grow-only counter keeps one count per replica and sums them; a PN-counter keeps two such counters for increments and decrements. Sets and maps have CRDT versions too.
- **Compensation**: allow the action, detect conflicts later, and fix them with a business process (refund, apology email, upgrade). Airlines overbook on purpose for this reason.
- **Reservations with expiry**: hold a seat or unit for a few minutes during checkout, so the strongly consistent step is short.

### Gotcha: the strongest component decides availability
If sign-up synchronously calls a global uniqueness service, sign-up is only as available as that service during a partition. That's often the right choice. Make it deliberately, and keep the rest of the product working when it's unavailable (users already signed in shouldn't be affected).

**Drill:** extend worksheet part 3 for an app running in **us-east, us-west and eu-west**. (a) Design username uniqueness so sign-ups are correct globally: where is the check, and what latency does a European sign-up pay? (b) Design the like counter so each region writes locally: what does each region store, how is the total computed, and what does a reader see during a partition? (c) For the "last seat" case, design a reservation-with-expiry flow and say which single step needs strong consistency.

<details>
<summary>Check</summary>

- (a) A single leader (or consensus group) owns the username table; a sign-up does a conditional insert there. From Europe with the leader in us-east: ~80 ms extra per sign-up, often more with the commit's own round trip (section 2). Acceptable for a once-per-user action. During a partition, European sign-ups fail or are queued.
- (b) Each region keeps its own count per post (a grow-only counter, or PN-counter if unlikes exist) and replicates it; the total is the sum of all regions' counts. During a partition each region shows its own up-to-date count plus the last known counts of the others: a slightly low total, never a lost like.
- (c) Step 1: atomically create a hold `(seat, expires_at = now + 10 min)` if no live hold or booking exists: **this is the strongly consistent step**. Step 2: payment, async-friendly. Step 3: convert the hold to a booking before expiry; expired holds are released by a background job. Browsing seat maps can be stale.

</details>

---

## Further reading
- [Martin Kleppmann: Please stop calling databases CP or AP](https://martin.kleppmann.com/2015/05/11/please-stop-calling-databases-cp-or-ap.html)
- [Jepsen: Consistency models](https://jepsen.io/consistency)
- [DeCandia et al.: Dynamo, Amazon's highly available key-value store (SOSP 2007)](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf)
- [PostgreSQL docs: Synchronous replication](https://www.postgresql.org/docs/current/warm-standby.html#SYNCHRONOUS-REPLICATION)
- [PostgreSQL docs: `synchronous_commit` and other WAL settings](https://www.postgresql.org/docs/current/runtime-config-wal.html)
- [The Raft consensus algorithm](https://raft.github.io/)

Back to [the lesson](README.md).
