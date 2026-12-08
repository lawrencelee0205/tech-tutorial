# 013 · Choosing a data store: SQL vs NoSQL

> Track: `system-design` · Level: intermediate · Time: ~25 min

## Why it matters (2 min)
The database is the hardest component to replace. Code can be rewritten; five years of data in the wrong shape, plus every query written against it, cannot be moved in a weekend. "SQL or NoSQL?" is the wrong question. The right ones are: what are the **access patterns**, what **consistency** does each one need, and **who will operate** the store at 3 a.m.? The answers depend on your product, your team and your budget, which is why this stays a judgment call even when a tool can generate the schema for you.

## Core concepts (8–10 min)

**Start from access patterns, not data shapes.** List the reads and writes with rough rates: "get a listing by ID, ~600/s", "a user's last 50 messages", "search listings by text and price". The store that serves the important ones cheaply wins. A data store is a set of trade-offs about which queries are cheap.

**The families:**

| Family | Examples | Model | Cheap | Expensive or missing |
|---|---|---|---|---|
| **Relational (SQL)** | PostgreSQL, MySQL | Tables, joins, constraints, ACID transactions | Ad hoc queries, joins, integrity rules, multi-row transactions | Writes beyond one primary (needs sharding, lesson 008) |
| **Key-value** | Redis/Valkey, DynamoDB | `key → value` | Get/put by key, sub-ms (in memory) to single-digit ms | Any query not by key |
| **Document** | MongoDB, Firestore | JSON-like documents, nested | Reading one aggregate in one go; flexible fields | Joins across documents; data shared by many documents |
| **Wide-column** | Cassandra, ScyllaDB, Bigtable, HBase | Partition key → sorted rows | Huge write rates; "rows for key X, sorted by time" | Anything not designed into the key; ad hoc queries |
| **Graph** | Neo4j, Amazon Neptune | Nodes and edges | Multi-hop traversals ("friends of friends who...") | Bulk aggregates, very high write rates |

"Wide-column" is not the same as **columnar** analytics stores (ClickHouse, BigQuery, Snowflake), which store each column together to scan billions of rows quickly.

**Postgres is the right default more often than people think.** One store gives you ACID, joins, constraints, **JSONB** for flexible fields (with GIN indexes), **declarative partitioning** for big append-only tables, full-text search, and extensions like PostGIS and pgvector. A well-tuned single primary handles thousands to tens of thousands of writes/s and several TB (order of magnitude). Move a data set out of it when you have a concrete reason:

| Signal | Consider |
|---|---|
| Write rate or data size beyond one primary, with simple key access | DynamoDB, Cassandra/ScyllaDB (or distributed SQL if you still need SQL) |
| Sub-ms reads of hot keys, counters, sessions | Redis/Valkey (as a cache or with a known durability trade-off) |
| Relevance-ranked text search, facets, typo tolerance at scale | Elasticsearch/OpenSearch |
| Analytics over billions of events | A columnar warehouse |
| Deep, variable-depth traversals are the core feature | A graph database |
| Files, images, video, backups | Object storage (S3, GCS, Azure Blob) |

**Denormalization** copies data so a read needs no join: a listing document that embeds the seller's name, or a `messages_by_conversation` table. Reads get cheaper; every write now has to update every copy, and copies drift. Do it for a measured hot read path, and decide what keeps the copies in sync.

**The other stores every system ends up with:** a **search engine** (an inverted index, refreshed asynchronously from the source of truth) and **object storage** for blobs (the database stores the key and metadata; clients upload and download with presigned URLs).

**Polyglot persistence** means each data set lives in the store that fits it. The cost is real: each store needs backups, upgrades, monitoring, access control, on-call knowledge and a way to keep it in sync (outbox or CDC, lesson 005). Two stores your team knows well usually beat five that each fit perfectly.

```
           writes                 async (outbox / CDC)
 client ──────────▶ Postgres ─────────────────────────▶ search index
   │                (source of truth)                    (rebuildable)
   └── presigned PUT ──▶ object storage   (Postgres stores the key)
```

Consistency choices are covered in [006](../006-consistency-vs-availability/), splitting data across nodes in [008](../008-sharding-and-partitioning/). Relational modeling, query tuning, replication and partitioning are in the databases track: [001](../../../databases/1-beginner/001-relational-modeling-basics/), [008](../../../databases/2-intermediate/008-query-tuning/), [009](../../../databases/3-advanced/009-replication-and-read-replicas/), [010](../../../databases/3-advanced/010-partitioning/).

## Hands-on (10–15 min)
Fill in `exercise/worksheet.md`, then compare with `solution/worksheet.md`.

## Check yourself
1. A teammate wants MongoDB "because our product attributes vary by category". What do you ask, and what is the Postgres alternative?
2. Why can a Cassandra table answer "messages in conversation X, newest first" quickly but not "all messages containing the word *refund*"?
3. You add Elasticsearch for search. Name two new costs besides the servers.

<details>
<summary>Answers</summary>

1. Ask for the access patterns: do the queries join products to orders, sellers and stock, and need transactions across them? If yes, keep Postgres and put the varying attributes in a `jsonb` column with a GIN index. A document store fits when each document is read and written as one unit and rarely joined.
2. The table's partition key is the conversation and its clustering key is time, so that query reads one sorted partition. A word search has no key to look up: it would scan every partition. That needs an inverted index (a search engine).
3. Keeping it in sync (an outbox or CDC pipeline, plus handling lag and reindexing) and operating it (upgrades, mappings, monitoring, on-call). Also: a second place where data and access control can go wrong.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (access patterns, the NoSQL families, Postgres as the default and when it isn't, denormalization, search and object storage, polyglot persistence), each with a drill
- [Martin Fowler: Polyglot Persistence](https://martinfowler.com/bliki/PolyglotPersistence.html)
- [AWS: Best practices for designing and architecting with DynamoDB](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/best-practices.html)
- *Designing Data-Intensive Applications* (Martin Kleppmann), chapters 2 and 3: data models and storage engines

## Next
→ [014 · API styles: REST, RPC, GraphQL and gateways](../014-api-styles-rest-rpc-graphql-and-gateways/)
