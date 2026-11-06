# Worksheet: sharding a chat app's messages (solution)

## 1. Do you need to shard, and why?
- Messages/day: 50M × 40 = **2B**
- Writes: 2B / 86,400 ≈ **23,000/s** average, **~70,000/s** peak
- Storage: 2B × 400 B = **800 GB/day**; × 365 ≈ **292 TB/year**
- Shards: 292 TB / 2 TB ≈ **146 → ~150 shards**; × 3 replicas = **~450 nodes** for one year (and growing every year)
- Peak writes per shard: 70,000 / 150 ≈ **~470/s**, trivial for one node.

**Storage drives the shard count, not QPS.** That's worth noticing, because it opens alternatives: move messages older than ~90 days to cheaper storage (object storage, or a compressed cold tier), and the hot tier needs ~800 GB × 90 ≈ 72 TB → ~36 shards. Discord's real answer was a wide-column store (Cassandra, later ScyllaDB) built for exactly this data shape.

## 2. Choose the shard key
| Key | Verdict |
|---|---|
| `message_id` | Even spread, but loading one conversation hits *every* shard. Bad. |
| `sender_user_id` | A conversation's messages scatter across all participants' shards; loading it is a multi-shard merge. Bad for the main query. |
| `created_at` (range) | All current writes hit the newest shard. Classic hot spot. Bad. |
| **`conversation_id`** | The main read and the write each hit **one shard**; messages are stored together and can be ordered by `(conversation_id, message_id)`. **Pick this.** |

Rare query (search own messages): don't scatter-gather 150 shards for it. Index messages asynchronously into a search system (Elasticsearch/OpenSearch) keyed for search; eventual consistency of a few seconds is fine.

Hot spots: huge group channels (100k members, thousands of messages/min) all land on one shard. Mitigate by caching recent messages of busy channels, and splitting very large conversations into time buckets (`conversation_id + week`): that's what Discord did, which also caps partition size.

## 3. Rebalancing
- `mod N`, 4 → 5: a key stays only if `h mod 4 == h mod 5`, which holds for 4 of every 20 hash values → **80% moves = 8 TB**. 8,000,000 MB / 200 MB/s = 40,000 s ≈ **11 hours** of heavy copying, during which routing is ambiguous.
- Consistent hashing: the new node takes ~1/5 of the keys → **~2 TB**, 10,000 s ≈ **2.8 hours**, and only from its neighbours on the ring (virtual nodes spread that load across all old nodes).
- Day-one design: **fixed logical partitions** (e.g. 1,024, `partition = hash(conversation_id) mod 1024`) mapped to physical nodes in a small table. Adding a node = move some whole partitions (~205 of them to the new node, 1,024 / 5 ≈ 205) and update the map. The key → partition function never changes, and moving a partition is a well-understood copy-then-switch operation.

## 4. Scatter-gather
- Your cluster has no index on "flagged" across shards, so the query goes to **all ~150 shards** (asking each for its top 20) and merges 3,000 rows into 20.
- Probability at least one of 100 shards is slow: 1 − 0.99^100 ≈ 1 − 0.366 = **~63%**. Tail latency compounds with fan-out: the dashboard is "usually slow" even though each shard is "rarely slow".
- Better: when a message is flagged, publish an event (outbox, lesson 005) and write it to a dedicated `abuse_reports` table (small, unsharded, indexed by time) or to the search index. **Model data for each access pattern** instead of forcing every query through the shard key. It's fine for an internal dashboard to be a few seconds behind.
