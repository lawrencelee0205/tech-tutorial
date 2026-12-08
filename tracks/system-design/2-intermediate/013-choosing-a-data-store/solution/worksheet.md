# Worksheet: storage for a second-hand sports gear marketplace (solution)

One reasonable design. The things to check in your own answer: did you start from access patterns, keep one source of truth per data set, put blobs and analytics outside the transactional database, and count the cost of every extra store?

## 1. Access patterns
| Pattern | Rate | Latency | Staleness allowed | Shape |
|---|---|---|---|---|
| View a listing by ID | ~580/s avg, ~1,700/s peak | p99 < 100 ms | Seconds (price change can lag briefly) | Point lookup, very cacheable |
| Search listings | ~120/s avg, ~350/s peak | p99 < 300 ms | Seconds to a minute | Ranked text + filters + facets |
| Place an order (mark listing sold, create order, start payment) | ~0.35/s avg, ~1/s peak | p99 < 1 s | None: strong | Multi-row transaction |
| Create or edit a listing | ~0.6/s avg | p99 < 500 ms | Read-your-writes for the seller | Single-row write + photo upload |
| Last 50 messages in a conversation; send a message | ~58 writes/s avg, ~175/s peak | p99 < 100 ms | Read-your-writes | Range by key, newest first |
| Log a view event | ~580/s avg, ~1,700/s peak | Async, no user wait | Minutes to hours | Append-only stream |
| Seller sales report | Rare | Seconds | Hours | Aggregate |

The order is the multi-row transaction: two buyers must not both buy the one bike, so "mark listing sold" and "create order" commit together (or with a conditional update: `UPDATE listings SET status = 'sold' WHERE id = $1 AND status = 'active'`).

## 2. Estimates
- Views: 50M / 86,400 ≈ **580/s**, peak **~1,700/s**. Searches: 10M / 86,400 ≈ **120/s**, peak **~350/s**. Most listing views can be served from a cache or CDN.
- Listings: 20M × 2 KB ≈ **40 GB** (plus indexes, maybe 2–3×). Small for Postgres.
- Photos: 50,000 × 6 × 1 MB = **300 GB/day** → **~110 TB/year**. All 20M listings: 20M × 6 × 1 MB ≈ **120 TB**.
- Messages: 5M / 86,400 ≈ **58/s**, peak ~175/s. 5M × 300 B = **1.5 GB/day** → **~550 GB/year** → **~1.6 TB for 3 years** (before indexes).
- View events: **50M/day** × 200 B = **10 GB/day** → **~3.6 TB/year**, growing forever.
- Not in the transactional database: **photos** (120 TB of blobs; object storage) and **view events** (an append-only analytics stream; a warehouse or at least a separate, partitioned store). Messages *fit* in Postgres at this size (~58 writes/s and ~1.6 TB, partitioned by month); see section 3e.

## 3. Pick a store for each data set
a) **Postgres** (managed). Relational data with transactions and constraints: the order flow needs them. Source of truth for users, listings and orders.

b) **Postgres `jsonb`** column `attrs` on `listings`, with a GIN index. Categories change monthly; a document store would add a second source of truth for listings for no gain. Validate per-category schemas in the application (or a `category_schemas` table).

c) **Object storage** (S3 or equivalent) behind a CDN, uploaded through presigned URLs. Postgres stores object keys and metadata. Lifecycle rules clean up unconfirmed uploads.

d) **A search engine** (Elasticsearch/OpenSearch, managed), fed from Postgres through an outbox or CDC. Faceted filters over 300 changing categories, relevance and typo tolerance are what it is for. *Also acceptable:* Postgres full-text search plus `jsonb` filters for a first version at 2M active listings and ~350 searches/s at peak, if you say when you would switch (facets, relevance tuning, query latency).

e) **Postgres**, in a `messages` table partitioned by month. ~58 writes/s and ~1.6 TB over 3 years are well inside one primary, and keeping it in Postgres means one store fewer. *Also acceptable:* DynamoDB or Cassandra keyed by conversation, if you argue that messaging will grow much faster than the rest, and accept the extra store.

f) **Event stream into a columnar warehouse** (for example a managed queue or log into BigQuery, Redshift, Snowflake or ClickHouse). Never on the transactional primary: 50M inserts/day of data nobody reads row by row. *Also acceptable at this size:* a separate Postgres database with daily partitions and short retention, if the analytics needs are simple.

g) **Redis/Valkey** (managed): listing-page cache (cache-aside, lesson 002) and "recently viewed" as a capped list per user. Losing it is an inconvenience, not data loss.

Result: Postgres, object storage, a search engine, a cache, and a warehouse. Postgres and object storage are unavoidable; the cache is cheap; search and the warehouse are the two real decisions. For 8 engineers with one infrastructure person, **use managed services for all of them**, and consider starting without the dedicated search engine.

## 4. Model two of them
**a) Listing attributes**
```sql
CREATE TABLE listings (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    seller_id   bigint  NOT NULL REFERENCES users(id),
    category_id integer NOT NULL REFERENCES categories(id),
    title       text    NOT NULL,
    price_cents integer NOT NULL CHECK (price_cents >= 0),
    currency    char(3) NOT NULL,
    status      text    NOT NULL CHECK (status IN ('draft', 'active', 'sold', 'expired')),
    brand       text,                                    -- promoted: filtered in almost every category
    attrs       jsonb   NOT NULL DEFAULT '{}',           -- {"frame_cm": 54, "wheel_in": 29}
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON listings (category_id, brand, price_cents) WHERE status = 'active';
CREATE INDEX ON listings USING gin (attrs jsonb_path_ops);
```
Query: `WHERE category_id = $bikes AND brand = 'Acme' AND price_cents < 80000 AND status = 'active' AND (attrs->>'frame_cm')::int BETWEEN 52 AND 56`. The B-tree index narrows by category, brand and price; the range on `frame_cm` is a filter on the remaining rows (a GIN `@>` index helps equality, not ranges). If frame-size ranges become a hot filter, add an expression index on `((attrs->>'frame_cm')::int)`, or let the search engine serve this query. Columns: everything shared, constrained, joined or sorted on. `jsonb`: everything category-specific.

**b) Messages** (Postgres version)
```sql
CREATE TABLE conversations (
    id              bigint PRIMARY KEY,
    listing_id      bigint NOT NULL REFERENCES listings(id),
    buyer_id        bigint NOT NULL,
    seller_id       bigint NOT NULL,
    last_message_at timestamptz NOT NULL               -- denormalized for the inbox
);
CREATE INDEX ON conversations (buyer_id, last_message_at DESC);
CREATE INDEX ON conversations (seller_id, last_message_at DESC);

CREATE TABLE messages (
    conversation_id bigint NOT NULL,
    sent_at         timestamptz NOT NULL,
    id              bigint NOT NULL,
    sender_id       bigint NOT NULL,
    body            text   NOT NULL,
    PRIMARY KEY (conversation_id, sent_at, id)
) PARTITION BY RANGE (sent_at);                        -- monthly; drop after 3 years
```
"Last 50" = `WHERE conversation_id = $1 ORDER BY sent_at DESC LIMIT 50`, pruned to recent partitions if you also bound `sent_at`. The inbox reads `conversations` by user. Cassandra/DynamoDB answers are fine if they key messages by conversation (bucketed by month for long conversations) and keep a separate "conversations by user" table, which is the same denormalization made explicit.

## 5. Denormalization and keeping copies in sync
- Owned elsewhere: **seller name** and **seller rating** (users/reviews), **favourite count** (favourites), **first photo URL** (photos). Title and price are the listing's own fields, but the *search index* holds copies of all of them.
- Search index: updated asynchronously from Postgres via an outbox or CDC (lesson 005); staleness of seconds is fine. A full reindex from Postgres must be possible at any time.
- Favourite count: an async counter (increment from an event, or recompute periodically); minutes stale is fine. Updating it in the same transaction makes a popular listing's row a lock hot spot.
- Seller rating: recomputed when a review is written, pushed to the index asynchronously; minutes stale is fine.
- Seller rename: (1) update `users` in Postgres (source of truth, synchronous); (2) the outbox emits `seller.renamed`; (3) a consumer reindexes that seller's active listings in batches (40 on average; tens of thousands for a large shop); (4) search shows the old name for seconds to minutes. Pages that read from Postgres show the new name at once. Orders keep the name *at the time of purchase*: that is a snapshot, not a copy, and must not change.

## 6. Costs and what changes at 10×
Work per store (managed services reduce, but don't remove it):
- **Postgres:** backups and tested restores, major version upgrades, partition maintenance, replica lag monitoring, query reviews.
- **Object storage:** bucket policies and public-access settings, lifecycle rules, orphan cleanup, CDN configuration, erasure of a user's photos on request.
- **Search engine:** index mappings, reindex procedure, sync lag alerting, version upgrades, cluster sizing.
- **Cache:** eviction policy, memory alerts, behaviour on a cold cache (lesson 002).
- **Warehouse and event pipeline:** schema changes, cost control, data retention and personal-data rules.
That is a lot for one infrastructure person, which is the argument for managed services and for not adding a sixth store without a strong reason.

At 10×:
- **View events** (500M/day, ~100 GB/day) were already outside Postgres; scale the pipeline and warehouse.
- **Messages** move first if anything does: ~580 writes/s average, ~16 TB over 3 years. Postgres can still take the writes, but the size and the per-conversation access pattern make DynamoDB or Cassandra (keyed by conversation, bucketed by month) a reasonable move. *Also acceptable:* stay on Postgres and move messages to their own database or shard by conversation (lesson 008).
- **Search** scales horizontally by adding nodes and shards.
- **Users, listings and orders stay in Postgres**: ~400 GB of listings and ~3.5 orders/s on average are still small for one primary with read replicas. The transactional core is the last thing to move, and probably never does.
