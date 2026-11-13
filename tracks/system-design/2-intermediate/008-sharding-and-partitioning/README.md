# 008 · Sharding and partitioning

> Track: `system-design` · Level: intermediate · Time: ~25 min

## Why it matters (2 min)
When data or write traffic outgrows one machine, you split it across many. The **shard key** you choose decides which queries stay cheap, which become scatter-gather across every shard, and where hot spots appear, and it's very expensive to change later. Choosing it requires knowing the access patterns and how the product will grow, which is exactly the context an AI assistant doesn't have.

## Core concepts (8–10 min)

**Shard last.** Sharding adds permanent complexity: cross-shard queries, cross-shard transactions, rebalancing, operational load. First try: a bigger machine (vertical scaling goes far: a few TB of RAM, 100+ cores), read replicas (for read load), caching, archiving old data, and splitting unrelated tables into separate databases. Shard when **write throughput or data size** exceeds one primary.

**Strategies:**

| Strategy | How | Good | Bad |
|---|---|---|---|
| Range | `user_id 1–1M → shard 1`, or by date | Range scans; easy to reason about | Hot spots: monotonic keys (timestamps, auto-increment IDs) send all new writes to the last shard |
| Hash | `shard = hash(key) mod N` | Even spread | No range scans; changing N moves almost everything |
| Consistent hashing | Keys and nodes on a hash ring; key goes to the next node clockwise; each node owns many *virtual nodes* | Adding a node moves only ~1/N of keys | More complex; still no range scans |
| Directory / lookup | A table maps key (or tenant) → shard | Full control; move one tenant at a time | The directory is a critical dependency (cache it heavily) |

**A good shard key:**
1. **High cardinality and even spread**: many distinct values, none dominating.
2. **Query locality**: most queries include the key, so they hit one shard. ("Get conversation messages" → key on `conversation_id`.)
3. **Transactions stay local**: data that must change atomically lives on the same shard.
4. **No monotonic hot spot**: don't range-shard on time.

**Hot spots** happen anyway: a celebrity user, a huge tenant, a viral post. Mitigations: cache the hot reads; split a hot key into sub-keys (`post:123#0..#9`, aggregate on read); give a giant tenant a dedicated shard (easy with a directory).

**Resharding.** `mod N` → `mod N+1` relocates ~N/(N+1) of keys (4 → 5 nodes: 80%). Two common fixes:
- **Consistent hashing**: adding the 5th node moves only ~1/5 of keys.
- **Many logical shards** (e.g. 1,024 partitions) mapped onto few physical nodes. Resharding = moving whole partitions and updating the map; the key → partition function never changes.

Live migration: dual-write (or CDC) to the new location, backfill, verify, switch reads, stop the old writes.

**Cross-shard queries** ("top 20 orders across all customers") either fan out to every shard and merge (*scatter-gather*: slow, and the slowest shard sets the latency) or are served from a separate store built for that query (a search index, an analytics warehouse, a denormalized table keyed differently).

## Hands-on (10–15 min)
Fill in `exercise/worksheet.md`, then compare with `solution/worksheet.md`.

## Check yourself
1. Why is `created_at` usually a bad range-shard key for a write-heavy table?
2. You have 8 nodes using `hash(key) mod 8` and add a 9th. Roughly what share of keys move? With consistent hashing?
3. A query fans out to 50 shards; each shard is slower than 100 ms 2% of the time. How often is the whole query slower than 100 ms?

<details>
<summary>Answers</summary>

1. All new rows have the latest timestamp, so every write lands on the newest shard (one hot shard, others idle).
2. `mod`: about 8/9 ≈ **89%**. Consistent hashing: about 1/9 ≈ **11%** (the new node's share).
3. 1 − 0.98^50 ≈ 1 − 0.36 = **~64%** of queries. Fan-out amplifies tail latency; avoid it on hot paths.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (shard last, strategies, choosing a shard key, hot spots, resharding, cross-shard queries), each with a drill
- [Discord: How Discord stores trillions of messages](https://discord.com/blog/how-discord-stores-trillions-of-messages)
- [Amazon Dynamo paper (consistent hashing, quorums)](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf)

## Next
→ [009 · Design a URL shortener](../../3-advanced/009-design-a-url-shortener/)
