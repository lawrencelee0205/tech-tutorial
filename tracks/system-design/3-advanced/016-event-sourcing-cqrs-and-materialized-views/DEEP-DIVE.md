# 016 · Deep dive: Event sourcing, CQRS and materialized views

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small design or estimation task that extends `exercise/worksheet.md` (the concert ticketing platform). Write your answer on paper or under a "Drills" heading in your copy of the worksheet, then check it against the criteria given with the drill (expected numbers are included where there is one right answer).

All latency and throughput figures below are approximate, order-of-magnitude values. SQL snippets use PostgreSQL syntax. Measure your own system before relying on any of them.

Contents:
1. [The event store and aggregates](#1-the-event-store-and-aggregates)
2. [Snapshots](#2-snapshots)
3. [Projections, materialized views and rebuilds](#3-projections-materialized-views-and-rebuilds)
4. [Read-your-writes with eventually consistent views](#4-read-your-writes-with-eventually-consistent-views)
5. [Event versioning and erasure](#5-event-versioning-and-erasure)
6. [CDC, the outbox, and when event sourcing is worth it](#6-cdc-the-outbox-and-when-event-sourcing-is-worth-it)

---

## 1. The event store and aggregates

### An event store in one table
You don't need a special product to start. A relational table with two constraints does the core job:

```sql
CREATE TABLE events (
    global_position bigserial   PRIMARY KEY,         -- order across all streams (see gotcha below)
    stream_id       text        NOT NULL,            -- e.g. 'section-show42-A12'
    version         int         NOT NULL,            -- 1, 2, 3 ... within the stream
    type            text        NOT NULL,            -- 'SeatsHeld'
    schema_version  int         NOT NULL DEFAULT 1,
    data            jsonb       NOT NULL,
    metadata        jsonb       NOT NULL,            -- command id, user id, correlation id
    recorded_at     timestamptz NOT NULL DEFAULT now(),
    UNIQUE (stream_id, version)                      -- optimistic concurrency
);

-- Append "if the stream is still at version 7": insert versions 8, 9, ...
-- A unique violation means someone else appended first: reload and retry the command.
```

The command handler loads the stream, folds it into state, checks the invariant ("these seats are free"), and appends new events with the next version numbers. Two concurrent commands on the same stream can't both win, because only one can insert version 8.

### What dedicated stores add
| Option | Gives you | Watch out for |
|---|---|---|
| Postgres/MySQL table (alone or via a library such as Marten) | Transactions, constraints, tooling you already run | Global ordering for projections (gotcha below); you build subscriptions yourself |
| KurrentDB (formerly EventStoreDB) | Streams, expected-version appends, subscriptions, projections built in | Another database to operate and learn |
| Kafka as the *only* store | Durable ordered log, great for distribution | No "append if stream is at version *n*" per key, so invariants need another mechanism; retention and compaction settings can delete history |

Many teams keep the event store in their relational database and publish events to Kafka afterwards for other services ([lesson 015](../015-event-driven-architecture/)).

### Gotcha: global order is not commit order
`bigserial` values are handed out when a row is inserted, not when its transaction commits. Transaction A takes position 100, transaction B takes 101 and commits first. A projector that has read up to 101 and then asks for "position > 101" skips 100 forever. Fixes: read only up to a position below which no transaction is still in flight (libraries call this a high-water mark), or serialise appends through one writer. Know which one your library does.

### Choosing the aggregate (stream) boundary
An aggregate is the unit of consistency: one stream, appended to one command at a time. Pick it around the **invariant** you must enforce, and no bigger:
- Too big (one stream per concert): every purchase contends on one stream.
- Too small (one stream per seat): "hold these 4 seats together" spans 4 streams, and most stores can't append to several streams atomically, so you need a saga with compensation.

**Drill:** worksheet section 3 gives a stadium on-sale: **30,000 orders in 15 minutes**, about **6 inventory events** per completed order (including abandoned holds), and the first minute runs at **5×** the average rate. One append (load, check, commit) holds a stream for about **5 ms**, so one stream handles at most ~200 appends/s. (a) What is the average and peak append rate on the inventory if the whole show is one stream? (b) What does each stream see if inventory is split into 50 sections? (c) Why not one stream per seat?
*Check:* (a) 180,000 / 900 s = **200/s** average (already at the stream's limit) and **~1,000/s** in the first minute, so commands queue and fail with version conflicts. (b) **4/s** average, **~20/s** peak per section, about 10% of capacity. (c) Multi-seat holds would span streams, and without atomic multi-stream appends you need compensation for partial holds. Your answer should say that a "best available seats across the stadium" feature then needs a coordinator that picks a section first.

---

## 2. Snapshots

### What a snapshot is
A snapshot is the folded state of a stream at version *n*, stored next to the stream. Loading becomes "read the latest snapshot, then replay events after *n*".

```sql
CREATE TABLE snapshots (
    stream_id      text  NOT NULL,
    version        int   NOT NULL,       -- state includes events 1..version
    state_schema   int   NOT NULL,       -- bump when the state's shape changes
    state          jsonb NOT NULL,
    PRIMARY KEY (stream_id, version)
);
```

### Rules
- **A snapshot is a cache, not a source of truth.** Deleting every snapshot must be safe; it only makes loads slower.
- **Version the state shape.** When the aggregate's code changes, old snapshots may not match. The simple fix is to ignore snapshots whose `state_schema` is old and rebuild them lazily.
- **Snapshot on a rule**, e.g. every 100–500 events, written asynchronously after the append, so snapshotting never slows a command.
- **Don't reach for snapshots first.** Most streams are short (an order has tens of events). If a stream grows without bound, ask whether the boundary is wrong ("an account forever" vs "an account per statement period") before adding snapshots.
- **Alternative:** keep hot aggregates in memory in a single writer process per stream and load from the store only on start-up or failover.

**Drill:** after the stadium on-sale, each of the 50 section streams holds about **3,600 events**. Loading and folding costs about **20 µs per event** (deserialisation included). (a) How long does loading a section take without snapshots? (b) At the peak of ~20 commands/s per section, how much load work per second does that create, per section? (c) With a snapshot every 200 events, what is the worst-case load?
*Check:* (a) 3,600 × 20 µs ≈ **72 ms**. (b) 20 × 72 ms ≈ **1.4 s of work per second** per section, more than one core each, and growing as the stream grows. (c) At most 199 events after the snapshot ≈ **4 ms** plus one snapshot read (~1 ms). Your answer should also mention the in-memory single-writer alternative.

---

## 3. Projections, materialized views and rebuilds

### A projector that survives crashes
A projector reads events in global order, updates its view, and records how far it got. Do both **in the same transaction**, or the view and the checkpoint drift apart on a crash:

```sql
BEGIN;
INSERT INTO my_tickets (customer_id, ticket_id, show_id, seat, status)
VALUES ($1, $2, $3, $4, 'valid')
ON CONFLICT (ticket_id) DO NOTHING;                 -- idempotent: replays are harmless
UPDATE projection_checkpoints SET position = $5 WHERE name = 'my_tickets_v3';
COMMIT;
```

If the view lives in another store (Elasticsearch, Redis), you can't share a transaction. Make every update idempotent (upserts keyed by a business ID, or "apply only if the event's stream version is newer than what I stored") and accept at-least-once delivery, as in [lesson 005](../../2-intermediate/005-queues-and-async-processing/).

### Kinds of read models
| Read model | Shape | Example |
|---|---|---|
| **Materialized view** | Denormalised rows for one screen | Seat map per show: `section → seats → status` |
| **Index table** | Secondary key → primary keys | `email → order_ids`, for support lookups in a store that only reads by key |
| **Aggregate / counter view** | Pre-computed sums | Tickets sold and revenue per show per day |
| **Search index** | Full text, facets | Show search by artist, city, date |
| Feed / inbox | Per-user lists built by fan-out | The home feed in [lesson 010](../010-design-a-news-feed/) |

Each view subscribes only to the event types it needs and ignores the rest.

### Rebuilding without downtime
1. Deploy projector `v4` writing into a **new** table, starting at position 0.
2. Let it catch up while `v3` keeps serving reads.
3. When `v4` is within seconds of the head, switch reads (a config flag or a database view), then retire `v3`.

Rebuild speed is the operational limit of event sourcing. Make it fast with batching (many events per transaction), parallelism by partition key (all events for one show go to one worker, so per-show order holds), and by disabling secondary indexes until the bulk load finishes.

**Drill:** the platform has stored about **3.6M events/day** for **2 years** (worksheet section 3). A projector processes about **5,000 events/s** with batching. (a) How long does a full rebuild of one view take? (b) With 20 workers partitioned by show ID? (c) The "sales per show per day" view parallelises cleanly; a "top 10 shows platform-wide today" view doesn't. Why, and what do you do?
*Check:* (a) 3.6M × 730 ≈ 2.6 billion events / 5,000/s ≈ 525,000 s ≈ **6 days**. (b) ≈ **7 hours** (if the store can serve 100,000 events/s of reads). (c) Top-10 needs a global view across partitions: build it as a second stage from the per-show view, or compute it at query time over the small per-show table. Your answer should say that a 6-day rebuild is a design smell: partition, or skip events the view ignores.

---

## 4. Read-your-writes with eventually consistent views

### Why it happens
The command commits at time *t*; the projector applies the event at *t* + lag. Lag is milliseconds on a quiet day and can be minutes during a spike or a rebuild. Any screen that reads a view right after a write can show the past, the same anomaly as replica lag in [lesson 006](../../2-intermediate/006-consistency-vs-availability/).

### Fixes, from cheapest to strongest
| Fix | How | Cost |
|---|---|---|
| Render from the command result | The command returns the new order and tickets; the confirmation page uses them | Easiest; only covers the next page |
| **Wait for position** | The command returns `global_position`; the query sends it back; the read side waits until its checkpoint ≥ that position (timeout ~1–2 s) | Extra request header and a short wait; needs a fallback on timeout |
| Read from the write model | For "my order" pages, load the aggregate directly for a few seconds after a write | Couples reads to the write store |
| Synchronous projection | Update that one view in the same transaction as the append | Slower appends; only possible if the view is in the same database |
| Optimistic UI | The client shows what it just did until the view catches up | Client complexity; must handle rejection |

### Invariants never read views
The seat map view will show seats as free that were held a second ago. That is fine **only** because the hold command checks seat state in the write model. Validating "seat is free" against a view turns harmless display lag into double-selling.

**Drill:** worksheet section 5. During the stadium on-sale, the `my_tickets` projection lags up to **60 s**. Buyers are redirected to "My tickets" **2 s** after paying. (a) Roughly how many of the 30,000 buyers see an empty page? (b) If **3%** of them contact support at **4 minutes** per contact, what does it cost? (c) Specify the wait-for-position fix: what is passed, where, what timeout, and what happens on timeout.
*Check:* (a) Essentially **all 30,000**. (b) 900 contacts ≈ **60 support hours** for one on-sale. (c) The payment command returns the position of `TicketsIssued`; the page request carries it; the read side waits up to ~2 s for its checkpoint to pass it; on timeout it renders the tickets from the command result (or the write model) with a "syncing" note. Your answer should say the 60 s lag itself is also a capacity problem to fix (more projector partitions).

---

## 5. Event versioning and erasure

### Evolving event schemas
Events are stored forever, and code changes weekly. Rules that keep you out of trouble:
- **Adding an optional field** is safe: old events lack it, and code uses a default.
- **Never change the meaning** of an existing field. If the meaning changes, add a new event type (`SeatsHeldV2` or a new name).
- **Upcasting:** a function that turns an old event shape into the current one when it's read, so the domain code only knows the newest shape. Chain them: v1 → v2 → v3.
- **Copy-and-transform** (rewrite a stream into a new one with migrated events) is the last resort, for when upcasting gets out of hand. Keep the old stream until the new one is verified.
- Events published to *other* services are a public contract ([lesson 015](../015-event-driven-architecture/)); internal events can evolve faster. Some teams keep them as separate types for this reason.

```python
def upcast_seats_held(e):
    if e.schema_version == 1:                      # v1: {"price": 49.5}, euros as a float
        e.data["price_minor"] = round(e.data.pop("price") * 100)   # round, never int()
        e.data["currency"] = "EUR"                 # v1 only ever sold in EUR (document why)
        e.schema_version = 2
    return e
```

### Erasure versus an immutable log
GDPR's right to erasure (Article 17) applies to personal data in events, snapshots, views, topics and backups. Options:

| Approach | How | Trade-off |
|---|---|---|
| **Keep personal data out of events** | Events carry `customer_id`; name and email live in a normal, deletable table | Simplest; views must join or look it up |
| **Crypto-shredding** | Encrypt personal fields with a per-person key held in a key store; erasure deletes the key | Works on immutable logs and copies; whether it counts as erasure is a legal judgment, so involve your DPO; plaintext copies in views and snapshots must still be deleted |
| Rewrite the stream | Copy the stream without the data and delete the original | Breaks immutability and is easy to get wrong; last resort |

Erasure has exceptions, e.g. data you must keep to meet a **legal obligation** such as tax records (Article 17(3)(b)). Deciding what is kept, for how long and why is a legal and product decision. Write it down per field.

**Drill:** worksheet section 6. (a) What does the upcaster above produce for a v1 event with `price: 19.99`, and what would `int(price * 100)` have produced? (b) A customer asks to be erased. List every place their name or email could live in the ticketing design, and what happens in each.
*Check:* (a) `round` gives **1999**; `int(19.99 * 100)` gives **1998**, because 19.99 × 100 is 1998.9999999999998 in binary floating point. (b) Events (encrypted fields: delete the key), the customer table, the `my_tickets` view, the support index table (`email → order_ids`), snapshots (should never hold plaintext personal data), search indexes, Kafka topics and analytics exports, and backups (expire on their normal schedule, documented). Invoices kept for tax law stay, with the legal basis recorded.

---

## 6. CDC, the outbox, and when event sourcing is worth it

### Three ways to get a stream of changes
| Approach | Source of truth | Events carry | Effort |
|---|---|---|---|
| **CDC** (Debezium, Postgres logical decoding) | State tables | Row before/after images | Low on the write side; schema changes leak to consumers |
| **Transactional outbox** | State tables | Domain events you design, written in the same transaction | Medium; see [lesson 005](../../2-intermediate/005-queues-and-async-processing/) |
| **Event sourcing** | The event log | Domain events, complete history | High: every write path, projections, versioning |

CDC reads the database's own write-ahead log, which is itself an append-only log of changes ([databases 011](../../../databases/3-advanced/011-mvcc-and-wal-internals/)). That's why it costs little: the database already keeps the log. What it can't give you is *intent*. A row going from `held` to `available` might be an expired hold, a cancellation or an admin fix, and a downstream consumer can't tell which.

### The "is it worth it" test, applied honestly
Answer per bounded context, in writing:
1. Is the **history itself** a requirement? (audit, disputes, regulators, "explain this number")
2. Is the domain a **sequence of meaningful facts**, not just edits to fields?
3. Are there **several read models** with different shapes, or likely future questions about old data?
4. Can the team **operate** it: rebuilds, versioning, lag in the UI, on-call for projectors?

Four yeses: event sourcing is a good fit. Yes to 1 only: an audit table or an outbox is usually enough. Yes to 3 only: CQRS with CDC. Mostly no: plain tables. Common failure stories have one shape: a whole system event-sourced because one part needed it, CRUD screens forced through commands and projections, and a team spending its time on rebuild tooling rather than features.

**Drill:** apply the test to three parts of the ticketing platform: (a) seat inventory and orders, (b) the venue catalogue (venues, seat layouts, edited a few times a year by staff), (c) customer profiles. For each, choose event sourcing, state + outbox, or state + CDC, and say what you'd lose by choosing the next-simpler option.
*Check:* (a) Event sourcing is defensible (disputes and chargebacks need "who held what when", several views, a fact-shaped domain); state + outbox is also acceptable if the team is new to ES. (b) State + CDC: no history requirement beyond a simple audit log; CDC feeds the seat map's layout data. (c) State + CDC or plain tables: CRUD, and personal data in a log makes erasure harder. Your answer should name a concrete loss for each downgrade (e.g. for (a) with an outbox: no rebuilding views from history the outbox didn't capture).

---

## Further reading
- [Microsoft Azure Architecture Center: Event Sourcing pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/event-sourcing)
- [Microsoft Azure Architecture Center: CQRS pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/cqrs)
- [Microsoft Azure Architecture Center: Materialized View pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/materialized-view)
- [Microsoft Azure Architecture Center: Index Table pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/index-table)
- [Martin Fowler: Event Sourcing](https://martinfowler.com/eaaDev/EventSourcing.html) and [CQRS](https://martinfowler.com/bliki/CQRS.html)
- [microservices.io: Event sourcing](https://microservices.io/patterns/data/event-sourcing.html)
- [Greg Young: Versioning in an Event Sourced System](https://leanpub.com/esversioning)
- [Martin Kleppmann: Turning the database inside-out](https://martin.kleppmann.com/2015/03/04/turning-the-database-inside-out.html)
- [Debezium documentation](https://debezium.io/documentation/)
- Martin Kleppmann, *Designing Data-Intensive Applications*, chapter 11

Back to [the lesson](README.md).
