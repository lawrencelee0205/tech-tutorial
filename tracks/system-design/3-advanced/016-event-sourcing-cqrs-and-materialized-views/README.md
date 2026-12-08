# 016 · Event sourcing, CQRS and materialized views

> Track: `system-design` · Level: advanced · Time: ~35–40 min

## Why it matters (2 min)
Most systems store **current state** and overwrite it: the row says `status = 'refunded'`, and *why*, *when* and *what it was before* are gone unless someone thought to log them. Event sourcing keeps the history as the source of truth; CQRS and materialized views let you shape that data differently for every screen. Together they solve real problems (audit, disputes, many divergent read models) and create new ones (eventual consistency, schema evolution, deleting personal data from an "immutable" log). They are also among the most over-applied patterns in the industry. Deciding *whether* a part of your system deserves them is the judgment call this lesson is about.

## Core concepts (8–10 min)

**Event sourcing.** Instead of updating a row, append an immutable **event** (a past-tense fact: `SeatsHeld`, `OrderPaid`) to a **stream** per entity (an **aggregate**, e.g. one order). Current state is a left fold over the stream. Writes use **optimistic concurrency**: "append these events if the stream is still at version 7", enforced by a unique `(stream_id, version)`. The log is append-only; corrections are new, compensating events (like the ledger in [lesson 011](../011-design-a-payments-system/)).

**CQRS** (Command Query Responsibility Segregation): the model that *validates and changes* state is separate from the models that *answer queries*. CQRS does not require event sourcing (two tables fed by the same transaction is CQRS too), but event sourcing almost requires CQRS, because "replay every stream" is not a query plan.

**Projections build materialized views.** A projector reads the event log in order and updates **read models** (tables, search indexes, caches) shaped for one query each. An **index table** is a read model that is just a secondary index: `email → order_ids` over a store that can only look up by key. The news feed in [lesson 010](../010-design-a-news-feed/) is a materialized view built by fan-out.

```
 command ──▶ [ aggregate: load stream, check invariants ] ──append(expected v7)──▶ [ event store ]
                                                                                        │ ordered log
                         ┌────────────────────────┬───────────────────────────────────┤
                         ▼                        ▼                                   ▼
                  [ seat map view ]      [ my-tickets view ]               [ sales-by-day view ]
                         ▲                        ▲  (each lags the log by ms to seconds)
 query ──────────────────┴────────────────────────┘
```

| Concern | What goes wrong | Usual fix |
|---|---|---|
| Long streams | Loading an aggregate replays 100k events | **Snapshots**: state at version *n*, replay only the tail. A snapshot is a cache; you can delete it |
| New or buggy view | You need a view over data from two years ago | **Rebuild** the projection from event 0 into a new table, swap when caught up |
| **Read-your-writes** | User pays, opens "My tickets", sees nothing (the view lags) | Return the result from the command; or wait until the view reaches the write's log position; see [lesson 006](../../2-intermediate/006-consistency-vs-availability/) |
| Schema change | Old events don't match new code | **Versioned events** and **upcasting** (transform old shapes on read); never edit stored events in place |
| GDPR erasure | "Delete my data" vs an immutable log | Keep personal data out of events, or **crypto-shredding**: encrypt it with a per-person key and delete the key |
| Invariants | Checking "seat is free" against a stale view | Check invariants **only in the write model**; views are for display |

**The pragmatic alternative: change data capture (CDC).** Keep a normal state-based database and stream its row changes from the write-ahead log (Debezium, Postgres logical replication; see [databases 011](../../../databases/3-advanced/011-mvcc-and-wal-internals/)) into read models. You get materialized views and an integration stream without rewriting the write side. You lose the *business intent* (a row change says `status: held → available`, not "hold expired" vs "refunded"); an outbox table ([lesson 005](../../2-intermediate/005-queues-and-async-processing/)) can add intent where it matters.

**When event sourcing is worth it** (apply per bounded context, never to the whole company): (1) the **history is a requirement**, not a nice-to-have (audit, regulators, disputes, "why is this balance X?"); (2) the domain is naturally a **sequence of facts** (ledgers, orders, workflows, bookings); (3) you need **several different read models** or expect to ask new questions of old data; and (4) the team can afford the cost: projection operations, event versioning, eventual consistency in the UI. If (1) is false, start with state + CDC or an outbox. Event-driven integration between services ([lesson 015](../015-event-driven-architecture/)) is a separate decision; you can publish events without event-sourcing anything.

## Hands-on (25–30 min)
Work through `exercise/worksheet.md`, then compare with `solution/worksheet.md`.

## Check yourself
1. Your "My tickets" view is built by a projection that lags 1–2 s. A buyer pays and is redirected straight to it. Name two fixes.
2. A projection had a bug for three months that miscounted refunds. How do you fix the data, and what does event sourcing give you here that a state-based design wouldn't?
3. A team proposes event sourcing for a user-profile service (name, avatar, preferences) "for flexibility". What do you ask?

<details>
<summary>Answers</summary>

1. Return the purchased tickets in the command's response and render from that; or return the event's log position and have the read side wait (with a short timeout) until the view has processed it; or serve that one page from the write model for a few seconds after a write. Showing a "processing" state is a fallback, not a fix.
2. Fix the projector, rebuild the view from event 0 into a new table, and switch reads over once it has caught up. The events were never wrong, only the derived view, so no data is lost. In a state-based design the wrong numbers *are* the data, and you'd need to reconstruct them from logs, if any exist.
3. Run the test: is the profile's history a business requirement? Is the domain a sequence of meaningful facts, or just edits? Are there several read models? Usually the answer is no: it's CRUD, and personal data in an immutable log makes GDPR harder. Suggest a plain table, plus CDC or an audit table if someone needs history.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (the event store and aggregates, snapshots, projections and rebuilds, read-your-writes, versioning and erasure, CDC and the "is it worth it" test), each with a drill
- [Microsoft Azure Architecture Center: Event Sourcing pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/event-sourcing) (and the linked [CQRS](https://learn.microsoft.com/en-us/azure/architecture/patterns/cqrs), [Materialized View](https://learn.microsoft.com/en-us/azure/architecture/patterns/materialized-view) and [Index Table](https://learn.microsoft.com/en-us/azure/architecture/patterns/index-table) pages)
- [Martin Fowler: CQRS](https://martinfowler.com/bliki/CQRS.html), which is blunt about when *not* to use it
- Martin Kleppmann, *Designing Data-Intensive Applications*, chapter 11 (stream processing, CDC and event sourcing)

## Next
→ [017 · Monoliths, microservices and migration](../017-monoliths-microservices-and-migration/)
