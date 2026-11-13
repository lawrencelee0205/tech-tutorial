# 008 · Deep dive: Sharding and partitioning

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small design or estimation task that extends `exercise/worksheet.md` (the chat app's messages). Write your answer on paper or under a "Drills" heading in your copy of the worksheet, then check it against the criteria given with the drill (expected numbers are included where there is one right answer).

All capacity and latency figures below are approximate, order-of-magnitude values. Measure your own hardware and workload before relying on them.

Contents:
1. [Shard last](#1-shard-last)
2. [Strategies](#2-strategies)
3. [Choosing a shard key](#3-choosing-a-shard-key)
4. [Hot spots](#4-hot-spots)
5. [Resharding](#5-resharding)
6. [Cross-shard queries](#6-cross-shard-queries)

---

## 1. Shard last

### What sharding costs you, permanently
Once data lives on several primaries, things that were free become projects:

| Was free on one database | After sharding |
|---|---|
| A transaction across any rows | Only within one shard; otherwise two-phase commit or a saga |
| Unique constraints (`UNIQUE(email)`) | Only on the shard key, or via a separate lookup table |
| Joins between any tables | Only between co-located rows |
| `ORDER BY ... LIMIT 20` over everything | Scatter-gather or a separate store (section 6) |
| One backup, one restore point | N backups that aren't consistent with each other unless you coordinate |
| Schema migrations | Run N times, partly failed states to handle |

### The alternatives, in the order to try them
1. **Fix the queries.** Missing indexes and N+1 patterns cause more "we need to shard" conversations than real limits.
2. **Scale up.** Large cloud instances have hundreds of vCPUs and several TB of RAM. A well-tuned single Postgres or MySQL primary often handles tens of thousands of writes/s (approximate, depends heavily on row size and indexes).
3. **Read replicas and caching** for read load. They do nothing for write throughput or total data size.
4. **Split by function.** Move unrelated tables (audit logs, sessions, analytics events) to their own databases. This is "sharding by feature", without a shard key.
5. **Archive or tier old data.** Many datasets are mostly cold. Keeping 90 days hot and the rest in object storage or a compressed store can shrink the hot set by an order of magnitude.
6. **Use a store that shards for you** (Cassandra/ScyllaDB, DynamoDB, CockroachDB, Spanner, Vitess, Citus) when the data shape fits. You still pick the key; you just don't write the routing layer.

### Signals that you really do need to shard
- Write throughput is near what one primary can sustain, *after* tuning.
- The dataset (or its working set) no longer fits on the largest practical node, or backups and restores take too long. Restore time is often the real limit: restoring 20 TB at ~500 MB/s (approximate) takes about 11 hours.
- You need to isolate tenants for noise, compliance or data residency.

**Drill:** rework worksheet section 1 with tiering. Keep 90 days of messages hot, and fill each 2 TB node only to 70% to leave headroom for growth and compaction. (a) How many hot shards do you need, and what is the peak write rate per shard? (b) How much data per year goes to the cold tier (before compression)? (c) Name one product feature that gets harder because of tiering.
*Check:* (a) 90 days × 800 GB = 72 TB; 72 / (2 × 0.7) ≈ 51.4, so **52 shards**; 70,000 / 52 ≈ **1,350 writes/s** per shard. (b) 292 − 72 = **220 TB/year**. (c) Any reasonable answer, such as scrolling far back in a conversation or searching old messages, which now hit a slower store.

---

## 2. Strategies

### How a router finds the shard
Every strategy is a function from key to shard, run by a routing layer (a library in the app, a proxy like Vitess's `vtgate`, or the database itself):

| Strategy | Lookup | Data to keep in sync |
|---|---|---|
| Range | Binary search over split points | A small list of ranges |
| Hash mod N | `hash(key) % N` | Just N |
| Consistent hashing | Binary search on a sorted ring of vnode positions | Ring membership |
| Jump consistent hash | A short loop, no table | Just N |
| Directory | Table lookup (cached) | One row per key or tenant |

### Consistent hashing in practice
Each physical node gets many points on the ring (virtual nodes). A key goes to the first vnode clockwise from `hash(key)`. Many vnodes per node give a smoother split and spread the work of a rebalance across all old nodes, not just the neighbours. The trade-off is ring size and metadata. Cassandra used 256 vnodes per node by default for years and lowered the default to 16 in 4.0, together with a smarter token allocation algorithm.

### Jump consistent hash
A Google paper (Lamping and Veach, 2014) gives a consistent hash with no ring and no memory:

```python
def jump_hash(key: int, num_buckets: int) -> int:
    """key: a 64-bit integer (hash your string key first). Returns 0..num_buckets-1."""
    b, j = -1, 0
    while j < num_buckets:
        b = j
        key = (key * 2862933555777941757 + 1) & 0xFFFFFFFFFFFFFFFF
        j = int((b + 1) * ((1 << 31) / ((key >> 33) + 1)))
    return b
```

Going from N to N + 1 buckets moves only ~1/(N + 1) of the keys, and every moved key goes to the new bucket. The catch: buckets are numbered 0..N−1, so you can only add or remove at the end. It suits "logical partition → storage node" mapping, not clusters where arbitrary nodes come and go.

### Range sharding done well
Range sharding is the right call when range scans are the main query (time series per device, a user's events in order). Systems like Bigtable, HBase, CockroachDB and Spanner split ranges automatically when they grow too large or too hot. The classic failure is a key whose newest values all fall in the last range. Fix it by leading the key with something high-cardinality: `(device_id, ts)` instead of `ts`.

### Directory sharding for multi-tenant apps
A directory (`tenant_id → shard`) is the most flexible scheme: move one tenant at a time, give a large customer its own hardware, pin EU tenants to EU shards. Treat the directory as critical infrastructure: replicate it, cache it in every router with a short TTL, and version the mapping so a router with a stale cache gets a "moved" error instead of writing to the wrong shard.

**Drill:** a B2B version of the chat app has 2,000 tenants. The largest tenant produces **8%** of all messages; most tenants are tiny. Using the worksheet's numbers (292 TB/year, 2 TB per node), (a) how much data does the largest tenant produce per year, and does sharding by `hash(tenant_id)` work? (b) Sketch a directory-based scheme that handles it. (c) Which of the four strategies would you use *inside* the large tenant's shards?
*Check:* (a) 0.08 × 292 ≈ **23 TB/year**, more than 11 nodes' worth, so one shard per tenant fails. (b) A directory maps small tenants to shared shards and the large tenant to a dedicated group of ~12+ shards. (c) Hash (or consistent hashing) on `conversation_id` within that group. Your answer should mention that the directory itself must be cached and highly available.

---

## 3. Choosing a shard key

### A checklist per candidate key
Write down your top queries with rough rates, then score each candidate:

| Question | Why it matters |
|---|---|
| What share of queries include this key? | Those hit one shard; the rest fan out |
| Do atomic multi-row writes share this key? | Keeps transactions single-shard |
| How many distinct values, and how skewed? | Limits how far you can split and how even it is |
| Does the busiest value fit on one shard, forever? | A single huge key can't be split by the key alone |
| Is it immutable? | Changing a shard key value means moving the row |
| Is it monotonic? | Only matters for range sharding (hot last range) |

### Co-location
Tables that are joined or written together should share the shard key so related rows live together. In Citus (a Postgres extension) that looks like:

```sql
SELECT create_distributed_table('conversations', 'conversation_id');
SELECT create_distributed_table('messages', 'conversation_id',
                                colocate_with => 'conversations');
-- Joins and transactions on one conversation_id stay on one node.
```

The same idea in a wide-column store is a partition key: `PRIMARY KEY ((conversation_id), message_id)` in Cassandra stores a conversation's messages together, sorted by `message_id`.

### Secondary access patterns
The shard key serves the main query. For the others, you have three tools:
- **A second copy keyed differently** (a "global secondary index"): e.g. `user_conversations` sharded by `user_id`. It's written asynchronously or in a separate step, so it's eventually consistent.
- **A search or analytics store** fed by change data capture.
- **Accept scatter-gather** when the query is rare and latency doesn't matter.

### Immutable keys and global uniqueness
Pick keys that never change. For globally unique IDs without a central sequence, use time-ordered IDs such as Snowflake-style IDs (timestamp + machine + sequence) or UUIDv7 (standardised in RFC 9562, 2024). Time-ordered IDs are fine with hash sharding; they're only a hot-spot problem as a *range* key.

**Drill:** the product adds an inbox: "list my 50 most recent conversations, ordered by last activity". Messages stay sharded by `conversation_id`. (a) Why is this query expensive as is? (b) Design a `user_conversations` table: its shard key, its columns and when it's updated. (c) At the worksheet's ~23,000 messages/s average, with an average of 5 participants per conversation, how many inbox updates per second does it cost? (d) What do you do for a 100k-member channel?
*Check:* (a) A user's conversations are spread across all shards: scatter-gather on every app open. (b) Sharded by `user_id`, with `(user_id, last_activity, conversation_id)`, updated asynchronously from a message event. (c) 23,000 × 5 ≈ **115,000 updates/s**, five times the message write rate. (d) Don't fan out to every member: update large channels' entries lazily or merge them at read time (the same push/pull trade-off as lesson 010).

---

## 4. Hot spots

### Kinds of hot spot
| Kind | Example | Fix |
|---|---|---|
| Hot key, reads | A viral post | Cache, replicate the key, in-process cache with a few seconds' TTL |
| Hot key, writes | A like counter on a viral post | Split into sub-keys, or buffer and batch increments |
| Hot partition, size | One huge conversation | Bucket by time (`conversation_id, week`) |
| Hot range | `created_at` range key | Lead with a high-cardinality key, or hash |
| Hot tenant | One customer with 10% of traffic | Dedicated shard via a directory |

### Write sharding a counter
A single row or key absorbs a limited write rate: lock contention on a hot row in a relational database often caps it around a thousand updates/s or less (approximate). DynamoDB documents per-partition limits of about 1,000 write units and 3,000 read units per second. To go past it, split the key:

```
write:  INCRBY likes:post123#{random 0..N-1} 1
read:   sum of likes:post123#0 .. likes:post123#N-1   (cache the sum for a few seconds)
```

Writes spread over N keys; reads now cost N lookups, so pick N from the write rate and cache the total. Detect hot keys with per-key metrics or sampling, and split only those; splitting every key makes every read N times more expensive.

### Bucketing a growing partition
A partition that grows forever eventually becomes too big to move, compact or cache. Bucketing adds a time component to the partition key: `(conversation_id, bucket)` where `bucket` is a week or a fixed number of messages. Reads of "latest 50" start at the newest bucket and step back only if it has fewer than 50. Discord used this approach (static time buckets per channel) for its messages.

**Drill:** a post in the chat app goes viral and receives **50,000 reactions/s** at peak. Assume one counter key absorbs about **1,000 writes/s**. (a) What is the minimum number of sub-keys? (b) A popular channel's page reads the total 20,000 times/s. Without caching, how many key reads per second is that? With a 2 s cache in each of 50 app instances? (c) What does a user see if the cache is 2 s stale, and is that acceptable?
*Check:* (a) 50,000 / 1,000 = **50 sub-keys** (add headroom, so 64 is a sensible choice). (b) 20,000 × 50 = **1,000,000 key reads/s** uncached; with caching, each instance re-reads every 2 s: 50 instances × 50 keys / 2 s = **1,250 key reads/s**. (c) A count that lags by up to 2 s; acceptable for reactions, not for something like an account balance.

---

## 5. Resharding

### Why `mod N` is so bad
A key stays put only if `h mod N == h mod (N + 1)`, which happens for 1 in every N + 1 hash values. So **N/(N + 1)** of keys move: 80% going from 4 to 5 nodes, 94% from 16 to 17. Almost every key moves, and during the move routing is ambiguous.

### Logical partitions: the boring, reliable fix
Hash keys into a **fixed** number of logical partitions (e.g. 1,024), and keep a small map from partition to physical node. Rebalancing moves whole partitions and updates the map. Rules of thumb:
- Choose far more partitions than you'll ever have nodes. With only 8 partitions on 5 nodes, some nodes hold 2 and some 1, so the busiest node holds 25% of the data instead of 20%. With 1,024, the worst node holds 205/1,024 ≈ 20.0%.
- But not so many that per-partition overhead (files, connections, metadata) dominates. Hundreds to a few thousand is a common range.
- Many systems use this design: Kafka topic partitions, Elasticsearch shards, Redis Cluster's 16,384 hash slots, Couchbase's vBuckets.

### Moving a partition online
1. **Copy** a snapshot of the partition to the new node.
2. **Catch up** with changes made since the snapshot (replication stream, CDC, or dual writes).
3. **Verify** (row counts, checksums per range).
4. **Switch** routing for that partition: briefly block writes to it, apply the final changes, update the map.
5. **Clean up** the old copy after a safety period.

Throttle the copy. Copying at full disk speed competes with production traffic; most teams cap it well below the maximum, which turns hours into a day or more. That's fine: rebalancing should be routine and boring, not an emergency.

### Reshard before you're full
Rebalancing adds load to nodes that are already busy. Trigger it at, say, 60–70% of capacity, not at 95%.

**Drill:** worksheet section 3 again, with fixed logical partitions. The cluster stores **10 TB** in **1,024** partitions on 4 nodes, and you add a 5th. (a) How many partitions move, and how much data is that? (b) How long does it take at 200 MB/s, and at a throttled 50 MB/s? (c) What is the most loaded node's share of data with 1,024 partitions, and what would it be with 8 partitions?
*Check:* (a) 1,024 / 5 ≈ **205 partitions** (204.8), each ~9.8 GB, so **~2 TB**. (b) ~10,000 s ≈ **2.8 hours** at 200 MB/s; **~11 hours** at 50 MB/s. (c) 205/1,024 ≈ **20.0%** vs **25%** (2 of 8) with 8 partitions. Your answer should list the copy, catch-up, verify and switch steps.

---

## 6. Cross-shard queries

### Tail latency compounds
If each shard is slow with probability *p*, a query that waits for all *N* shards is slow with probability **1 − (1 − p)^N**:

| *p* per shard | N = 10 | N = 50 | N = 150 |
|---|---|---|---|
| 1% | ~10% | ~39% | ~78% |
| 2% | ~18% | ~64% | ~95% |

So "rarely slow" shards make a fan-out query "usually slow".

### Making scatter-gather less painful
- **Push down limits and sorting.** Ask each shard for its top 20, then merge: N × 20 rows instead of whole tables. The merge itself is cheap (a heap over N sorted lists).
- **Hedged requests.** If a shard hasn't answered by roughly its p95 latency, send the same request to a replica and use whichever answers first. It costs a few percent extra load and cuts the tail sharply (described in Dean and Barroso's "The Tail at Scale").
- **Partial results** with a deadline: return what arrived in time and say the result may be incomplete. Fine for dashboards and search, not for money.
- **Limit concurrency** of fan-out queries, so one expensive dashboard can't saturate every shard at once.

### Cross-shard writes
When a write must touch two shards atomically, options in order of preference:
1. **Change the data model** so it doesn't (co-locate the rows).
2. **Saga / outbox**: do step 1, publish an event, do step 2, with compensating actions on failure. Each step is local; the whole is eventually consistent.
3. **Two-phase commit** (Postgres `PREPARE TRANSACTION`, XA, or a database with built-in distributed transactions). Correct but slower, and a coordinator failure can leave participants holding locks until it recovers.

**Drill:** extend worksheet section 4 (the abuse dashboard) to the 150-shard cluster from section 1. (a) How often is the query slow if each shard is slow 1% of the time? (b) With hedged requests, assume a shard is now slow only when both the original and the hedge are slow (0.01 × 0.01, treating them as independent). How often is the query slow now? (c) How many rows does the merge step receive for "top 20"? (d) Why is the `abuse_reports` table from the solution still the better answer?
*Check:* (a) 1 − 0.99^150 ≈ **78%**. (b) 1 − 0.9999^150 ≈ **1.5%**. (c) 150 × 20 = **3,000 rows**. (d) It's one small indexed query with no fan-out at all, and it doesn't load 150 production shards for an internal page. Your answer should note that the independence assumption is optimistic: if slowness comes from shared causes (a bad deploy, a noisy neighbour), hedging helps less.

---

## Further reading
- [Amazon Dynamo paper (consistent hashing, virtual nodes)](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf)
- [Lamping and Veach: A Fast, Minimal Memory, Consistent Hash Algorithm (arXiv)](https://arxiv.org/abs/1406.2294)
- Jeffrey Dean and Luiz André Barroso, "The Tail at Scale", *Communications of the ACM*, February 2013
- [Discord: How Discord stores billions of messages](https://discord.com/blog/how-discord-stores-billions-of-messages)
- [Citus documentation (distributed tables, co-location)](https://docs.citusdata.com/)
- [Amazon DynamoDB: best practices for partition keys](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/bp-partition-key-design.html)
- Martin Kleppmann, *Designing Data-Intensive Applications*, chapter 6 (Partitioning)

Back to [the lesson](README.md).
