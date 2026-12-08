# 013 · Deep dive: Choosing a data store

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small design or estimation task that extends `exercise/worksheet.md`. Write your answer on paper or under a "Drills" heading in your copy of the worksheet, then check it against the criteria given with the drill (expected numbers are included where there is one right answer).

All latency, throughput and size figures below are approximate, order-of-magnitude values. Product limits are as documented at the time of writing; check the current docs before relying on one. SQL snippets use PostgreSQL syntax.

Contents:
1. [Access patterns first](#1-access-patterns-first)
2. [The NoSQL families in practice](#2-the-nosql-families-in-practice)
3. [Postgres as the default, and when it isn't](#3-postgres-as-the-default-and-when-it-isnt)
4. [Denormalization](#4-denormalization)
5. [Search engines and object storage](#5-search-engines-and-object-storage)
6. [Polyglot persistence and its cost](#6-polyglot-persistence-and-its-cost)

---

## 1. Access patterns first

### Write them down as a table
Before naming a product, list every important read and write. One row per pattern:

| Pattern | Rate (avg / peak) | Latency target | Consistency | Shape |
|---|---|---|---|---|
| Get listing by ID | 600/s / 2,000/s | p99 < 50 ms | Stale by seconds is fine | Point lookup |
| Place an order (reserve item, charge, record) | 1/s / 10/s | p99 < 1 s | Strong, transactional | Multi-row write |
| Last 50 messages in a conversation | 100/s | p99 < 100 ms | Read-your-writes | Range scan by key, sorted |
| Search listings by text, price, location | 120/s | p99 < 300 ms | Seconds stale is fine | Ranked, faceted |
| Monthly sales report per seller | 1/min | Seconds | Hours stale is fine | Aggregate over many rows |

The table does most of the choosing. Point lookups and key-range scans fit almost anything. Multi-row transactions push towards a relational store. Ranked text search pushes towards a search index. Aggregates over billions of rows push towards a columnar store.

### Questions that decide the store
- **Known or unknown queries?** If the product is young and the queries will change every month, a relational store lets you add a query with an index. Key-value and wide-column stores make you design each query into the key up front; a new query often means a new table and a backfill.
- **What must be atomic?** If two pieces of data must change together (stock and order, balance and ledger entry), keep them in one store that can do a transaction across them.
- **What is the read/write ratio?** Read-heavy loads scale with replicas and caches (lesson 002). Write-heavy loads beyond one primary are the classic reason to leave a single relational node.
- **How big, and how fast does it grow?** 50 GB that grows 1 GB a month and 50 TB that grows 1 TB a day are different problems.
- **Who runs it?** A managed service your team already knows is worth a lot of theoretical fit.

### Access patterns change
Write down the patterns you expect in a year, not only today. The cost of a wrong choice is not the first version; it is the migration later, with live data and dual writes.

**Drill:** take the five patterns in the table above. For each, say which property dominates the choice (transactions, key lookup, range by key, ranking, large aggregates). Then add a sixth pattern from the worksheet scenario that you think would be the *first* to outgrow a single Postgres primary, and give its rate.
*Check:* order = transactions; listing by ID = key lookup (and cacheable); messages = range by key; search = ranking; report = large aggregate (fine on a replica at this size). A good sixth pattern is a high-volume append stream such as view or click events (hundreds to thousands per second, growing forever), not the orders table.

---

## 2. The NoSQL families in practice

### Key-value: DynamoDB as the example
A table has a **partition key** and an optional **sort key**. You can get an item by key, or query items with one partition key and a sort-key range. That's it, plus **global secondary indexes** (GSIs), which are copies of the data keyed differently and updated **asynchronously** (eventually consistent reads only).

Documented limits worth knowing: an item is at most **400 KB**, and a single partition serves on the order of **3,000 reads/s and 1,000 writes/s** (in capacity units). A hot key hits that ceiling no matter how big the table is, which is lesson 008's hot-spot problem again.

"Single-table design" stores several entity types in one table with keys like `PK = USER#42`, `SK = ORDER#2026-11-30#981`, so one query fetches a user and their recent orders. It is fast and cheap at scale, and hard to change when access patterns change.

### Document: embed or reference
A document store reads one aggregate in one round trip. The design question is what goes in the document:

| Embed (nest inside) | Reference (store an ID) |
|---|---|
| Owned by the parent, read with it | Shared by many parents, or read on its own |
| Bounded in size (an order's line items) | Unbounded (a user's messages, a post's comments) |
| Changes together with the parent | Changes independently (a seller's name) |

MongoDB caps a document at **16 MB** and has supported multi-document ACID transactions since version 4.0, so "no transactions" is no longer the reason to avoid it. The real trade-offs are that cross-document data is either joined in the application or duplicated, and schema rules live in validators and code instead of foreign keys.

### Wide-column: Cassandra and ScyllaDB
```sql
-- CQL: one table per query
CREATE TABLE messages_by_conversation (
    conversation_id uuid,
    sent_at         timeuuid,
    sender_id       uuid,
    body            text,
    PRIMARY KEY ((conversation_id), sent_at)
) WITH CLUSTERING ORDER BY (sent_at DESC);
```
The **partition key** picks the node; **clustering columns** sort rows inside the partition. Writes go to an append-only log-structured engine, so they are cheap and very high volume is normal. Reads are cheap only when they name a partition. There are no joins, and "filter on a non-key column" is either refused or a full scan. A common guideline is to keep partitions in the tens of MB (around 100 MB is often cited as an upper bound): an unbounded partition (one conversation that lives for years) is split into time **buckets** by adding, say, the month to the partition key.

Consistency is tunable per query (`ONE`, `QUORUM`, `ALL`); lesson 006 covers what W + R > N buys you.

### Graph
Graph databases store edges as first-class links, so each hop costs about the same however large the graph is.
```
// Cypher: sellers followed by people I follow, that I don't follow yet
MATCH (me:User {id: 42})-[:FOLLOWS]->(:User)-[:FOLLOWS]->(s:Seller)
WHERE NOT (me)-[:FOLLOWS]->(s)
RETURN s.id, count(*) AS score ORDER BY score DESC LIMIT 20
```
For two fixed hops, a relational store with an index on `follows(follower_id)` does the same with two joins or a recursive CTE. A graph database earns its cost when traversals are deep or variable-depth (fraud rings, network topology, permissions inheritance) and are the core feature, not one widget.

**Drill:** for `messages_by_conversation` above, estimate partition size. A busy support conversation gets 200 messages/day for 3 years, each row ~400 bytes on disk. Is one partition per conversation acceptable? If not, choose a bucket and recompute. Then write the DynamoDB key design (partition key and sort key) for the same query.
*Check:* 200 × 365 × 3 ≈ 219,000 rows × 400 B ≈ **~90 MB**: at the edge of the guideline, and the typical conversation is far smaller. Bucketing by month gives ~6,000 rows ≈ **~2.4 MB** per partition, at the cost of reading two buckets when the latest page spans a month boundary. DynamoDB: `PK = CONV#<id>`, `SK = <timestamp>#<message_id>`, queried with `ScanIndexForward = false` and `Limit = 50`.

---

## 3. Postgres as the default, and when it isn't

### JSONB for flexible attributes
```sql
CREATE TABLE listings (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    seller_id   bigint NOT NULL REFERENCES sellers(id),
    category    text   NOT NULL,
    price_cents integer NOT NULL CHECK (price_cents >= 0),
    attrs       jsonb  NOT NULL DEFAULT '{}'    -- {"size": "M", "brand": "Acme", "frame_cm": 54}
);
CREATE INDEX listings_attrs_gin ON listings USING gin (attrs jsonb_path_ops);

SELECT id FROM listings WHERE category = 'bikes' AND attrs @> '{"brand": "Acme"}';
```
Fields that every row has and that you filter, join or constrain on stay as real columns. Fields that vary by category go in `attrs`. You keep foreign keys and transactions around the flexible part.

Caveats:
- Updating one key **rewrites the whole JSONB value** (a new row version). Large documents with frequent small updates are a poor fit.
- Values over ~2 KB are compressed and stored out of line (TOAST), which adds a cost to every read of that column.
- The planner has weak statistics on keys inside JSONB, so estimates for `attrs->>'brand' = ...` can be poor. Promote hot filter keys to columns (generated columns work) or add expression indexes.
- There are no type or presence rules inside the document unless you add `CHECK` constraints or validate in code.

### Growing past "one big table"
Partitioning (databases track [010](../../../databases/3-advanced/010-partitioning/)) handles append-only tables that grow forever and cheap retention. Read replicas ([009](../../../databases/3-advanced/009-replication-and-read-replicas/)) handle read load. Extensions cover several "you need another database" cases: PostGIS for geospatial, pgvector for embeddings ([012](../../../databases/3-advanced/012-pgvector-and-vector-search/)), TimescaleDB for time series. Query problems are usually query problems, not database-choice problems: read the plan first ([008](../../../databases/2-intermediate/008-query-tuning/)).

### When it isn't the right default
- **Write throughput or size beyond one primary, with simple key access**: hundreds of thousands of writes/s, or hundreds of TB of key-addressed data. A key-value or wide-column store scales out by design; sharding Postgres yourself (lesson 008) is a large permanent cost.
- **Multi-region active-active writes**: Postgres has one writable primary per cluster. Options are a multi-region store (DynamoDB global tables, Cassandra) with conflict rules, or **distributed SQL** (Spanner, CockroachDB, YugabyteDB), which keeps SQL and transactions at the price of cross-region latency on writes (PACELC, lesson 006).
- **Analytics over billions of rows**: a row store reads whole rows; a columnar store reads only the columns a query needs and compresses them well. Replicate into a warehouse instead of running reports on the primary.
- **Sub-millisecond hot-key reads at very high rates**: a cache in front, not a replacement.
- **The team already runs something else well**: an organisation with deep MySQL or DynamoDB experience should usually use it. The default is about risk, and familiarity reduces risk.

**Drill:** for each workload, choose Postgres or something else and give one sentence of justification: (a) a B2B invoicing app, 200 tenants, 2 GB of data; (b) IoT sensor readings, 50,000 devices × 1 reading/s, kept 2 years, queried per device and per day; (c) a shopping cart for a flash sale, 30,000 cart writes/s for one hour; (d) product attributes that differ in every one of 400 categories.
*Check:* (a) Postgres, without hesitation. (b) 50,000 writes/s and ~3 trillion rows over 2 years: a time-series or wide-column store, or Postgres with TimescaleDB and batched inserts only if you have measured it; either answer must mention partitioning by time and retention. (c) A key-value store (DynamoDB, or Redis with a known durability trade-off) keyed by cart, with the order itself written to Postgres at checkout. (d) Postgres with a `jsonb` column and GIN index; no new store needed.

---

## 4. Denormalization

### Forms it takes

| Form | Example | Kept in sync by |
|---|---|---|
| Embedded copy | Seller name inside each listing document | Fan-out update when the seller renames |
| Precomputed aggregate | `listings.favourite_count` | Same transaction, or an async counter |
| Read model / query table | `messages_by_conversation`, `orders_by_seller` | Event consumer or CDC |
| Materialized view | `CREATE MATERIALIZED VIEW seller_stats ...` | `REFRESH ... CONCURRENTLY` on a schedule |
| Search index | Listing + seller + category in one document | Outbox or CDC, with reindex jobs |

### Copies are not the same as snapshots
A snapshot records what was true at a moment and must *not* change: the price on an order line (databases track [001](../../../databases/1-beginner/001-relational-modeling-basics/)). A denormalized copy is supposed to *track* the source. Write down which one each duplicated field is, because the sync rule is opposite.

### Choosing the sync mechanism
- **Same transaction** (counter column updated with the row): always correct, but the hot row becomes a lock bottleneck (one popular listing, thousands of favourites per minute).
- **Trigger**: correct and invisible to application code, which makes it easy to forget and hard to debug.
- **Async event / CDC**: no extra latency on the write and scales well, but the copy lags (usually ms to seconds, sometimes minutes) and needs idempotent consumers (lesson 005).
- **Scheduled rebuild**: simplest, and stale by up to the schedule interval. Fine for reports.

For each copy, state how stale it may be and what happens when it is wrong. A stale follower count is fine; a stale stock count that oversells is not.

**Drill:** listings embed the seller's display name for search results. 1% of 2M sellers rename each month, and a seller has 40 active listings on average (one power seller has 50,000). How many listing updates per month does renaming cause, and what is the worst single rename? Should the rename update listings synchronously?
*Check:* 20,000 renames × 40 ≈ **800,000** listing updates/month (trivial on average); the power seller's rename touches **50,000** rows at once. Do it asynchronously in batches, and accept the old name in search results for seconds to minutes. Your answer should note that the source of truth (the `sellers` row) changes synchronously.

---

## 5. Search engines and object storage

### Search engines
Elasticsearch and OpenSearch build an **inverted index** (term → list of documents), which makes text queries, relevance ranking, facets and typo tolerance cheap. They are **not** the source of truth: new documents become searchable after a refresh (1 s by default), mappings change by reindexing, and you should always be able to rebuild the index from the primary store.

Postgres full-text search (`tsvector` with a GIN index) and `pg_trgm` for fuzzy matching are enough for many products: a few million rows, simple ranking, no facets across many fields. Move to a search engine when relevance tuning, facets, multiple languages or query volume outgrow it, and keep the search index fed by an outbox or CDC (lesson 005), never by dual writes from the request path.

### Object storage
Files go in object storage (S3, Google Cloud Storage, Azure Blob Storage); the database stores the object key, size, content type and owner.
```
1. client → API:  "I want to upload photo.jpg (2.1 MB)"
2. API → client:  presigned PUT URL for key listings/981/3f9a.jpg (valid 10 min)
3. client → object store: PUT bytes directly (the API never streams them)
4. client → API:  "done"; API verifies the object exists, writes the metadata row
5. reads: CDN in front of the bucket, or presigned GET URLs for private files
```
Why not `bytea` columns: blobs make backups, replication and restores slow and expensive, and they compete with transactional data for cache and I/O. Object storage is cheap per GB, very durable by design, and scales without you thinking about it. Since December 2020, S3 provides strong read-after-write consistency for new objects and overwrites. Plan for **orphans** (uploads that were never confirmed) with a lifecycle rule or cleanup job, and for **lifecycle tiers** (move old objects to cheaper storage classes).

**Drill:** the worksheet's marketplace stores 6 photos per listing, each kept in 3 sizes totalling ~1 MB. There are 20M listings (active and sold). How much storage is that? If 10% of upload sessions are abandoned after the upload but before step 4, and 50,000 listings are created per day, how much orphaned data accumulates per month without a cleanup job?
*Check:* 20M × 6 × 1 MB ≈ **120 TB**, which is clearly object storage, not a database. Orphans: 5,000 abandoned sessions/day × 6 photos × ~1 MB (or less if resizing happens after confirmation) ≈ **30 GB/day**, ~**900 GB/month**. Your answer should propose a lifecycle rule on an `uploads/pending/` prefix or a job that deletes unconfirmed objects older than a day.

---

## 6. Polyglot persistence and its cost

### What each extra store costs
Every store you add brings a fixed list of work, regardless of how much data it holds:

| Area | Work |
|---|---|
| Operations | Provisioning, upgrades, capacity planning, failover drills |
| Data safety | Backups, *tested* restores, retention and deletion (GDPR erasure must reach every copy) |
| Security | Network rules, credentials, access control, audit logging, encryption settings |
| Observability | Metrics, alerts, dashboards, runbooks, on-call knowledge |
| Consistency | A sync pipeline, lag monitoring, reconciliation, a reindex or rebuild procedure |
| People | Someone who understands its failure modes at 3 a.m. |

Managed services remove the first row, mostly. They don't remove the rest.

### Consistency across stores
There is no transaction across Postgres and Elasticsearch, or Postgres and S3. Writes to the second store are either dual writes from the application (one can fail, and they drift) or asynchronous from the first store's log (outbox or CDC, which lag but converge). Choose the second, decide which store is the **source of truth** for each data set, and make every other copy rebuildable from it.

### A rule of thumb
Add a store when a concrete access pattern needs it and the cost of serving that pattern from the stores you already run is clearly higher than the list above. For a small team, "Postgres + object storage + a cache" covers a surprising range of products; search is usually the fourth. Write the reason down in a decision record, so the next person knows what would justify removing it.

**Drill:** a team of 6 engineers runs Postgres, Redis, Elasticsearch, MongoDB (for "product attributes") and Neo4j (for "people you may know", a widget on the profile page). For each store, say whether you would keep it and why, and list which data sets would move where. Estimate how many stores' upgrades, backups and on-call runbooks the team maintains before and after.
*Check:* keep Postgres (source of truth), Redis (cache, sessions), and probably Elasticsearch (if search is a core feature); fold MongoDB's product attributes into Postgres `jsonb`; replace Neo4j with a two-hop query or a nightly precomputed table in Postgres unless graph features are central to the product. Before: 5 stores; after: 3. Your answer should mention the migration cost and that "keep it" is acceptable if a store is well understood and cheap to run.

---

## Further reading
- [Martin Fowler: Polyglot Persistence](https://martinfowler.com/bliki/PolyglotPersistence.html)
- [Martin Fowler: NoSQL Distilled (summary and resources)](https://martinfowler.com/books/nosql.html)
- [PostgreSQL: JSON types and jsonb indexing](https://www.postgresql.org/docs/current/datatype-json.html)
- [AWS: DynamoDB best practices](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/best-practices.html)
- [Apache Cassandra: data modeling](https://cassandra.apache.org/doc/latest/cassandra/developing/data-modeling/index.html)
- [Amazon S3: data consistency model](https://docs.aws.amazon.com/AmazonS3/latest/userguide/Welcome.html#ConsistencyModel)
- *Designing Data-Intensive Applications* (Martin Kleppmann), chapters 2 and 3

Back to [the lesson](README.md).
