# 015 · Event-driven architecture

> Track: `system-design` · Level: advanced · Time: ~35–40 min

## Why it matters (2 min)
Once a business process spans several services (order, payment, inventory, shipping), you can no longer wrap it in one database transaction. Events let services react to each other without knowing about each other, which buys decoupling and resilience, and costs you a process that nobody can see in one place, data that is briefly inconsistent, and failures that need explicit "undo" steps. Which steps can be undone, what the customer sees while the system is half-way through, and who gets paged when a compensation fails are business decisions, not broker settings.

## Core concepts (8–10 min)

**Messages, commands and events.** A **message** is the envelope a broker carries. What's inside decides the coupling:

| | Command | Event |
|---|---|---|
| Meaning | "Please do X" (`ReservePayment`) | "X happened" (`OrderPlaced`), a fact in the past tense |
| Receivers | Exactly one, which may refuse | Zero to many; the publisher doesn't know who |
| Owned by | The receiver (it defines its API) | The publisher (it defines the fact) |
| Typical channel | Point-to-point queue | **Publish/subscribe** topic: every subscriber gets a copy |

**Choreography vs orchestration.** In **choreography** each service listens for events and publishes its own; the flow emerges. In **orchestration** one component (an orchestrator, often a workflow engine) sends commands and tracks the state of the whole flow.

```
choreography:  Order ─OrderPlaced─▶ Inventory ─StockReserved─▶ Payment ─PaymentAuthorized─▶ Shipping
                 ▲                                                                              │
                 └──────────────────────────── ShipmentCreated ◀────────────────────────────────┘

orchestration:          ┌─ReserveStock──▶ Inventory
               Order ─▶ [ order saga orchestrator ] ─AuthorizePayment─▶ Payment
                        └─CreateShipment─▶ Shipping       (each replies with an event; state in one table)
```

Choreography is simple for 2–3 steps and has no central component, but the flow lives in nobody's code and cyclic dependencies creep in. Orchestration keeps the flow, its timeouts and its failure handling in one readable place, at the cost of one more service that knows about everyone.

**Sagas.** A **saga** is a sequence of local transactions, each in one service, where every step that can be undone has a **compensating transaction**: a new action that semantically reverses it (release stock, void an authorization, issue a refund). Nothing is rolled back; the history shows both the step and its reversal. Order steps so that the ones most likely to fail and cheapest to undo come first, and the irreversible one (the **pivot**, e.g. dispatching a parcel) comes last. Sagas have **no isolation**: other requests see intermediate states, so model them explicitly (`PENDING`, `RESERVED`) instead of pretending they don't exist.

**Consumers in practice.**
- **At-least-once delivery** is the default, so every consumer must be **idempotent** (dedupe table or natural idempotency, lesson [005](../../2-intermediate/005-queues-and-async-processing/)). Publish events with the **transactional outbox** (lessons 005 and [011](../011-design-a-payments-system/)).
- **Competing consumers:** N instances read one queue; each message goes to one of them. Scales throughput, loses global order.
- **Sequential convoy:** when order matters per entity, partition by key (`order_id`): order holds within a key, keys run in parallel. Parallelism is capped by the number of partitions, and one hot key is processed by one consumer at a time.
- **Claim check:** put a large payload (a 20 MB invoice PDF) in object storage and send only a reference. Brokers cap message size.
- **Async request-reply:** a client needs a result from slow async work: return `202 Accepted` with a status URL, let the client poll (with `Retry-After`) or receive a callback.

**Schemas are contracts.** Events outlive the code that wrote them. Add only optional fields with defaults, never change a field's type or meaning, and publish a new event version for breaking changes. A schema registry can check compatibility in CI.

**The observability bill.** There is no single stack trace for "why is order 981 stuck?". You need a correlation ID on every message, trace context propagated through message headers (backend [011 · Distributed tracing](../../../backend/3-advanced/011-distributed-tracing-with-otel/)), consumer lag per subscription, and a way to see each saga instance's current step.

## Hands-on (25–30 min)
Work through `exercise/worksheet.md`, then compare with `solution/worksheet.md`.

## Check yourself
1. `ChargeCard` and `CardCharged`: which is a command and which an event, and who owns each one's schema?
2. In a saga, payment authorization fails after stock was reserved. What happens, and why isn't it a rollback?
3. A topic has 6 partitions keyed by `order_id`. You scale its consumer group from 6 to 12 instances. What happens to throughput, and why?

<details>
<summary>Answers</summary>

1. `ChargeCard` is a command: addressed to the payment service, which owns its contract and may refuse it. `CardCharged` is an event: a fact the payment service publishes and owns; any number of subscribers may react, and the publisher doesn't know them.
2. The saga runs the compensations for the completed steps in reverse order: release the stock reservation, then mark the order cancelled (and tell the customer). Each is a new local transaction that other services and users may already have observed the effects of; a rollback would mean the reservation never existed, which is impossible once it was committed and visible.
3. Nothing improves: each partition is consumed by at most one instance in a group, so 6 instances sit idle. Raise the partition count (planned up front, because adding partitions changes which partition a key maps to and breaks per-key ordering during the switch), or make each consumer faster.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (messages, commands and events; choreography vs orchestration; sagas and compensations; consumers, ordering and idempotency; claim check and async request-reply; schemas and observability), each with a drill
- [Martin Fowler: What do you mean by "Event-Driven"?](https://martinfowler.com/articles/201701-event-driven.html)
- [Azure Architecture Center: Saga distributed transactions pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/saga)
- [microservices.io: Pattern: Saga](https://microservices.io/patterns/data/saga.html)

## Next
→ [016 · Event sourcing, CQRS and materialized views](../016-event-sourcing-cqrs-and-materialized-views/)
