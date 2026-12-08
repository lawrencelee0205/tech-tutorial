# 015 · Deep dive: Event-driven architecture

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small design or estimation task that extends `exercise/worksheet.md` (the event-driven checkout). Write your answer on paper or under a "Drills" heading in your copy of the worksheet, then check it against the criteria given with the drill (expected numbers are included where there is one right answer).

All latency and throughput figures below are approximate, order-of-magnitude values. Broker behaviour differs between products and versions: check the documentation of the one you run before relying on a detail.

Contents:
1. [Messages, commands and events](#1-messages-commands-and-events)
2. [Choreography vs orchestration](#2-choreography-vs-orchestration)
3. [Sagas and compensating transactions](#3-sagas-and-compensating-transactions)
4. [Consumers: competing, ordered, idempotent](#4-consumers-competing-ordered-idempotent)
5. [Claim check and async request-reply](#5-claim-check-and-async-request-reply)
6. [Schemas and observability](#6-schemas-and-observability)

---

## 1. Messages, commands and events

### What an event carries
Martin Fowler separates several things people mean by "event-driven". Two of them decide most of your coupling:

| Style | Payload | Consumer needs to... | Trade-off |
|---|---|---|---|
| **Event notification** | IDs only: `OrderPlaced { order_id }` | Call back the publisher for details | Small, stable events; consumers depend on the publisher's API being up |
| **Event-carried state transfer** | The data consumers need: items, address, totals | Nothing; it keeps its own copy | Consumers work when the publisher is down; bigger events, more schema to keep compatible, copies of personal data spread |

Neither is right by default. A good test: if most consumers would immediately call back for the same fields, put those fields in the event.

### Internal vs public events
A service's **domain events** (fine-grained, may change with the code) are not the same as **integration events** published for other teams. Publishing your internal events directly turns every refactoring into a breaking change for someone else. Translate at the boundary.

### The envelope
```jsonc
{
  "id": "evt_01J9...",                 // unique: consumers dedupe on it
  "type": "shop.order.placed",
  "specversion": "1.0",
  "source": "/services/order",
  "time": "2026-11-27T10:15:02Z",
  "subject": "order/981",              // the entity key; also the partition key
  "dataschema": "https://schemas.example.internal/order-placed/v3",
  "data": { "order_id": "981", "customer_id": "c_17", "total_minor": 4599, "currency": "EUR" }
}
```
These field names follow **CloudEvents**, a CNCF specification whose required attributes are `id`, `source`, `specversion` and `type`. Correlation and causation IDs and the W3C `traceparent` usually travel as message headers (CloudEvents defines extensions for some of them).

### Pub/sub mechanics
Publish/subscribe means **each subscriber gets its own copy and its own position**: a slow analytics consumer doesn't delay Payment. How brokers do it:

| Broker | Fan-out | Each subscriber's position |
|---|---|---|
| Kafka | A topic; each consumer group reads all of it | One offset per partition per group |
| RabbitMQ | An exchange routes copies into one queue per subscriber | The queue itself |
| Amazon SNS + SQS | An SNS topic delivers to one SQS queue per subscriber | The queue itself |

With a log (Kafka), a new subscriber can also replay history up to the retention period; with queues, it only sees messages published after it subscribed.

**Drill:** take your message list from worksheet section 1. (a) For `OrderPlaced`, Shipping needs the delivery address and Email needs the customer's name. Would you use event notification or event-carried state transfer, and what does your choice cost if the Order service is down for 5 minutes during the sale (~120 orders/s)? (b) Name one message in your list that a careless design would call an event but is really a command.
*Check:* (a) Either is acceptable with a reason. Notification means ~120 × 2 = ~240 callbacks/s fail for 5 minutes (~70,000 consumer retries to absorb) and couples consumers to Order's availability; state transfer avoids that but copies personal data into Shipping and Email, which then need their own retention rules. (b) Anything with one intended receiver and an imperative meaning, e.g. `PaymentRequired` or `OrderNeedsShipping`: name it `AuthorizePayment` and send it to Payment's queue.

---

## 2. Choreography vs orchestration

| | Choreography | Orchestration |
|---|---|---|
| Who knows the flow | Nobody; it emerges from subscriptions | The orchestrator |
| Coupling | Services know event types, not each other | The orchestrator knows every participant's commands |
| Adding a step | Change the subscriptions of the neighbours | Change the orchestrator, add the participant |
| Failure handling | Spread over every service | In one place, with timeouts and deadlines |
| Central component | None | One more service (or a workflow engine) to run |
| Answering "where is order 981?" | Reassemble it from logs and traces | Read one row |

### Smells
- An "event" with exactly one consumer that must act on it is a command in disguise.
- An event chain longer than about four or five hops, or a cycle (A reacts to B reacts to A).
- The same failure event subscribed to by three services that each "undo" something.
- Nobody can draw the flow without reading every service's code.

### Hybrids are normal
Choreography *between* business areas (Order publishes `OrderConfirmed`; Loyalty, Email and Analytics react), orchestration *within* one business process (the checkout saga). The orchestrator is usually owned by the team that owns the outcome, here the Order team.

### Building an orchestrator
Either a hand-rolled state table plus a message handler:

```sql
CREATE TABLE checkout_sagas (
    order_id     text PRIMARY KEY,
    state        text NOT NULL,          -- RESERVING, AUTHORIZING, BOOKING, CONFIRMED, CANCELLING, ...
    completed    text[] NOT NULL,        -- steps done, used to pick compensations
    deadline_at  timestamptz NOT NULL,
    attempts     int NOT NULL DEFAULT 0,
    last_error   text,
    version      int NOT NULL DEFAULT 0  -- compare-and-set on every transition
);
```

or a **durable workflow engine** (Temporal, AWS Step Functions, Camunda and others), which persists the state of each workflow, handles timers and retries, and lets you write the flow as code or a state machine. An engine saves a lot of plumbing and adds a critical dependency your team must learn and operate. For one or two sagas the table is often enough.

**Drill:** worksheet section 3 asked which services change for a fraud check. Count, for both styles: (a) the services whose code or subscriptions change, (b) the new message types. Then add a second change: if fraud is "uncertain", a human reviews the order within 4 hours. Where does that 4-hour timer live in each style?
*Check:* (a) Choreography: Fraud (new), Payment (now waits for `FraudCleared`), Inventory and Order (handle `FraudRejected`): **4 services**. Orchestration: the orchestrator plus Fraud: **2**. (b) About 2 new events in choreography (`FraudCleared`, `FraudRejected`); 1 command and 2 replies with orchestration. Timer: in choreography someone has to own it (Fraud, which is now holding Order's process); in orchestration it is a deadline in the saga state. Your answer should notice that a long human wait is where orchestration (or a workflow engine) clearly wins.

---

## 3. Sagas and compensating transactions

The idea comes from a 1987 database paper by Garcia-Molina and Salem: split a long transaction into a sequence of shorter ones, each with a compensating transaction. In microservices each step is a local transaction in one service.

### Three kinds of step

| Kind | Meaning | Checkout example |
|---|---|---|
| **Compensatable** | Can be semantically undone later | Reserve stock, authorize card, book carrier |
| **Pivot** | The point of no return: if it commits, the saga runs to completion | Confirm the order to the customer |
| **Retriable** | After the pivot; must eventually succeed, so it is retried, not undone | Capture payment at dispatch, send the invoice |

### Rules for compensations
- **Semantic, not exact.** A refund is not "un-charging"; fees may stay. An email can't be unsent; the compensation is a second email. Agree the business meaning with product and finance.
- **Idempotent and retriable.** It will run twice and it will meet a downstream outage.
- **Must not fail for business reasons.** "Release stock" can't be refused because stock changed meanwhile; design it as a commutative update (`available = available + 1`).
- **Run in reverse order** of the completed steps, and record each one, as you would a forward step.

### No isolation, so design for it
Other requests see a saga's intermediate states. The usual anomalies are **lost updates** (two sagas overwrite each other), **dirty reads** (reading a reservation that will be released) and **fuzzy reads** (reading the same record twice in one saga and getting different values). Common countermeasures, as listed on microservices.io:

| Countermeasure | Example |
|---|---|
| **Semantic lock** | Order is `PENDING` until confirmed; other features treat `PENDING` as "not final" |
| **Commutative updates** | Stock is adjusted by deltas, so order of release and reserve doesn't matter |
| **Pessimistic view** | Reorder steps so the risky update happens in a retriable step after the pivot |
| **Reread value** | Re-check a price or stock level before committing an update that depends on it |
| **By value** | Route high-risk orders (large amounts) to a stricter flow |

### Deadlines are part of the design
Each step needs a timeout, and the saga needs an overall deadline after which it compensates. Reservations should also expire on their own (a TTL), so a lost saga can't hold stock forever. These numbers come from the business: how long a customer waits, how long stock can be held in a sale.

**Drill:** quantify the step order from worksheet section 4. With 500,000 orders/day, 3% declines, 1% stock-outs and 0.2% address rejections: (a) with stock reserved *before* payment, how many card **voids** per day are needed, and how many stock reservations are released? (b) Swap the order (payment first). Recompute both. (c) Which order would you pick for the sale hour, when one product is scarce?
*Check:* (a) Voids only for address rejections: **~1,000/day**; releases for declines and address rejections: **~16,000/day**. (b) Voids for stock-outs and address rejections: **~6,000/day**; releases only for address rejections: **~1,000/day**. (c) Either, with reasons: stock first means customers never see a card hold for out-of-stock items; payment first means scarce stock is never held for a card that gets declined (each hold lasts the PSP call, ~0.4–3 s). Your answer should mention that a void costs a PSP call and may show the customer a temporary hold, while a release is an internal row update.

---

## 4. Consumers: competing, ordered, idempotent

### Competing consumers
Several instances read from one queue; each message goes to one of them. With SQS or RabbitMQ, the broker hands messages to whichever consumer asks; an unacknowledged message becomes visible again after a timeout (SQS calls it the **visibility timeout**). Set that timeout above your worst processing time, or a slow message gets processed twice in parallel.

How many consumers? Little's law again: **consumers ≈ arrival rate × processing time**, plus headroom. Adding consumers helps only until the next bottleneck (the database they all write to, or a vendor's rate limit).

### Sequential convoy: ordering per key
When messages for one entity must be handled in order, route them by key:

| Broker | Mechanism | Parallelism limit |
|---|---|---|
| Kafka | Partition = hash(key) mod partitions; one consumer per partition in a group | Number of partitions |
| Amazon SQS FIFO | `MessageGroupId`; one in-flight batch per group | Number of active groups |
| Azure Service Bus | Sessions (`SessionId`); one receiver holds a session at a time | Number of active sessions |

Gotchas:
- **Hot keys.** All messages for one key go through one consumer, one at a time. If that key's rate × processing time exceeds 1, its backlog grows without bound.
- **Head-of-line blocking.** A poison message stops every later message for its key (and, in Kafka, for its whole partition). Sending it to a DLQ and moving on breaks the ordering you asked for; decide per message type whether to park the whole key instead.
- **Repartitioning.** Adding Kafka partitions changes hash(key) mod N, so new messages for a key may land on a different partition than its older ones. Choose the partition count with growth in mind.
- **Do you need order at all?** Often a version number or a conditional update makes the consumer tolerate any order, and then you get full parallelism back.

### Idempotent and order-tolerant consumers
Lesson [005](../../2-intermediate/005-queues-and-async-processing/) covers the dedupe table and lesson [011](../011-design-a-payments-system/) the outbox and webhook dedupe. One more tool for out-of-order events, a version guard:

```sql
UPDATE order_view
SET    status = $2, version = $3
WHERE  order_id = $1 AND version < $3;   -- an older event arriving late changes nothing
```

**Drill:** worksheet section 2 partitioned reservations by product ID. The hot product gets ~46 reservations/s during the sale hour and each takes 25 ms. (a) What is that partition's maximum throughput, and how fast does its backlog grow? (b) How big is the backlog after the hour, and how long does a new message on that partition then wait? (c) Give two fixes.
*Check:* (a) 1 / 0.025 s = **40/s**; the backlog grows by **~6/s**. (b) ~6 × 3,600 ≈ **~23,000 messages**, a wait of 23,000 / 40 ≈ **~570 s (about 9–10 minutes)**, longer if other products share the partition. (c) Key by `order_id` and use an atomic conditional decrement so order doesn't matter; or split the hot product's stock into several buckets with their own keys; or make the handler faster (batching). Your answer should notice that the broker itself was never the bottleneck.

---

## 5. Claim check and async request-reply

### Claim check
Brokers limit message size (defaults are typically somewhere between about 256 KB and 1 MB; check yours), and big messages slow every consumer and replication. Store the payload elsewhere and send a reference:

```json
{ "type": "shop.invoice.issued", "subject": "order/981",
  "data": { "invoice_ref": "s3://invoices/2026/11/981.pdf", "sha256": "9f2c...", "size_bytes": 2097152 } }
```

Decisions that come with it:
- **Lifetime.** The object must outlive the longest consumer lag plus any replay window. A log replayed after 7 days whose objects were deleted after 3 is broken.
- **Access.** Consumers fetch with their own credentials, or the event carries a pre-signed URL that may expire before a lagging consumer reads it.
- **Integrity and order.** Write the object *before* publishing, and include a hash so a consumer can detect a wrong or partial object.
- **Deletion.** Personal data in claim-checked objects needs the same retention and erasure rules as your databases.

### Async request-reply over HTTP
```http
POST /orders                       → 202 Accepted
                                     Location: /orders/981/status
GET /orders/981/status             → 200 {"state": "processing"}   Retry-After: 1
GET /orders/981/status             → 303 See Other                 Location: /orders/981
```

Alternatives: a webhook callback (for server-to-server clients), or push to the browser over SSE or WebSocket. Over messaging, the same pattern uses a **reply-to** address and a **correlation ID** on the request. Gotchas: the status endpoint needs its own capacity (polling multiplies reads), clients need a give-up time, and the status must survive a restart (store it, don't keep it in memory).

**Drill:** (a) At the sale peak (~116 orders/s) the checkout page polls every 1 s. If an average order completes in ~1.2 s, about how many status requests per second does that create? What if a PSP slowdown makes every page poll for its full 10 s limit? (b) How much invoice storage does Shipping add per day (500,000 orders × 2 MB)? (c) Why must Shipping upload the PDF before publishing `InvoiceIssued`, and not after?
*Check:* (a) ~2 polls per order ≈ **~230 requests/s**; at the 10 s limit, **~1,160 requests/s**, five times more, exactly when the system is struggling. Your answer should mention `Retry-After` with a growing interval, or push instead of polling. (b) **~1 TB/day**. (c) If it published first, a consumer could fetch a reference to an object that doesn't exist yet (or never will, if Shipping crashes in between).

---

## 6. Schemas and observability

### Compatibility, precisely
The terms as schema registries (for example Confluent Schema Registry) use them:

| Mode | Guarantee | Who upgrades first |
|---|---|---|
| **Backward** | Consumers on the new schema can read data written with the old one | Consumers |
| **Forward** | Consumers on the old schema can read data written with the new one | Producers |
| **Full** | Both | Either |

With many consumers you don't control, and logs that get replayed, aim for **full** (transitive, across all versions) compatibility on public events.

| Change | Safe? |
|---|---|
| Add an optional field with a default | Yes |
| Remove an optional field that had a default | Usually; check that nobody depends on it |
| Add a required field | No: old events lack it |
| Rename a field | No: it is a remove plus an add |
| Change a type (`int` → `string`) or the meaning/unit (euros → cents) | No, and a unit change is the worst: it passes every schema check |

For a breaking change: publish a new version (`order.placed.v4`) alongside the old one, move consumers, and retire the old one when no consumer reads it. Consumers should be **tolerant readers**: ignore fields they don't know, and don't fail on missing optional ones.

### Observability
There is no single call stack, so you build the "stack trace" from metadata:
- **Correlation ID** on every message and log line in one business flow; **causation ID** pointing at the message that caused this one, so you can rebuild the tree.
- **Trace context in message headers.** OpenTelemetry's messaging conventions define producer and consumer spans; when a consumer processes a batch from many traces, it uses **span links** instead of one parent. See backend [011 · Distributed tracing](../../../backend/3-advanced/011-distributed-tracing-with-otel/).
- **Metrics:** consumer lag in *seconds* per subscription, DLQ depth and age, saga instances per state and their age, compensation rate.
- **An event catalog.** Who publishes and who consumes each event (AsyncAPI is one format for this). Without it, nobody knows who breaks when a schema changes.

**Drill:** (a) Classify each proposed change to `PaymentAuthorized` as safe or breaking, and give the rollout for the breaking ones: add optional `card_brand`; rename `amount` to `amount_minor`; change `amount` from euros (decimal) to cents (integer) in place; remove the unused optional `legacy_ref`. (b) Write the alert rule that would have caught the hot-partition problem in section 4 before customers complained.
*Check:* (a) `card_brand`: safe. Rename: breaking; add `amount_minor`, keep `amount`, migrate consumers, remove later. Unit change in place: breaking and dangerous because the type check may not catch it; use a new field or a new version. Remove `legacy_ref`: safe only after the catalog or registry shows no consumer reads it. (b) Something like "consumer lag above 60 s on any partition of the reservations topic for 2 minutes" (time-based, per partition); a queue-depth or error-rate alert would have missed it.

---

## Further reading
- [Martin Fowler: What do you mean by "Event-Driven"?](https://martinfowler.com/articles/201701-event-driven.html)
- [microservices.io: Pattern: Saga](https://microservices.io/patterns/data/saga.html)
- [Azure Architecture Center: Saga distributed transactions pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/saga)
- [Azure Architecture Center: Competing Consumers pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/competing-consumers)
- [Azure Architecture Center: Sequential Convoy pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/sequential-convoy)
- [Azure Architecture Center: Claim-Check pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/claim-check)
- [Azure Architecture Center: Asynchronous Request-Reply pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/async-request-reply)
- [CloudEvents specification](https://cloudevents.io/)
- [OpenTelemetry: semantic conventions for messaging spans](https://opentelemetry.io/docs/specs/semconv/messaging/messaging-spans/)
- [AWS Builders' Library: Avoiding insurmountable queue backlogs](https://aws.amazon.com/builders-library/avoiding-insurmountable-queue-backlogs/)

Back to [the lesson](README.md).
