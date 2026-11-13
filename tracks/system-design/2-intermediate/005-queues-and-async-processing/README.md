# 005 · Queues and async processing

> Track: `system-design` · Level: intermediate · Time: ~25 min

## Why it matters (2 min)
Queues let you absorb traffic spikes, decouple services and retry failed work, and they quietly change your correctness guarantees. Messages *will* be delivered twice, arrive late, or get stuck. Deciding what must happen synchronously, what a duplicate costs the business, and how big a backlog is acceptable are product and risk calls that no framework makes for you.

## Core concepts (8–10 min)

```
producer ──▶ [ queue / topic ] ──▶ consumer ──▶ side effect (DB write, email, API call)
                  │                    │
                  │       fails N times│
                  └────────────────────┴──▶ [ dead-letter queue ] ──▶ alert, inspect, replay
```

**Why async:** the user waits only for the critical part (save the order), the rest (email, invoice PDF, analytics) happens later; spikes are buffered instead of overloading downstream systems; failed work is retried instead of lost.

**Delivery semantics:**

| | Meaning | How it happens |
|---|---|---|
| At-most-once | May be lost, never duplicated | Ack *before* processing |
| **At-least-once** | Never lost, may be duplicated | Ack *after* processing; a crash before the ack → redelivery. **The practical default** (SQS, Kafka, RabbitMQ) |
| "Exactly-once" | Each message has its effect once | Really **at-least-once + idempotent consumer**. Brokers' exactly-once features only cover their own boundaries, never your email provider |

**Idempotent consumers.** Assume every message arrives twice. Options:
- *Naturally idempotent* operations: `SET status = 'shipped'`, upserts by a business key.
- *Dedupe table*: insert the message ID into `processed_messages` (unique constraint) **in the same DB transaction** as the side effect. A duplicate fails the insert and is skipped.
- *External side effects* (email, payment API): pass an idempotency key to the provider, or record "sent" and accept a rare duplicate where that's tolerable.

**Retries and the DLQ.** Retry transient failures with exponential backoff and jitter. After N attempts, move the message to a **dead-letter queue** so one *poison message* doesn't block or burn the consumer forever. A DLQ without an alert and a replay tool is just a place where data goes to die.

**Backpressure.** If producers outpace consumers, the backlog grows without bound. Watch **consumer lag / oldest message age** (not just queue depth), scale consumers, bound the queue, and when the downstream is the bottleneck, slow producers or shed low-priority work. More consumers don't help if they all hammer the same saturated database.

**The dual-write problem and the outbox pattern.** `db.commit(order); broker.publish(event)` can crash between the two steps, so you get an order with no event (or an event for a rolled-back order). Fix: write the event to an **outbox table in the same transaction** as the order; a relay (poller or change-data-capture like Debezium) publishes outbox rows and marks them sent. That's at-least-once again, so consumers dedupe.

```
BEGIN; INSERT INTO orders ...; INSERT INTO outbox (event_id, type, payload) ...; COMMIT;
relay: SELECT unsent FROM outbox → publish → mark sent      (crash = republish = duplicate, fine)
```

**Ordering.** Most queues guarantee order only within a partition / message group. Partition by entity ID (e.g. `order_id`) if per-entity order matters, and make consumers tolerate out-of-order events (version numbers) anyway.

## Hands-on (10–15 min)
Fill in `exercise/worksheet.md`, then compare with `solution/worksheet.md`.

## Check yourself
1. Why is "exactly-once delivery" misleading, and what do you build instead?
2. A service saves an order, then publishes `OrderCreated`. What can go wrong, and what pattern fixes it?
3. Queue depth is flat at 50,000, but customers complain confirmations arrive late. Which metric should you have been watching?

<details>
<summary>Answers</summary>

1. Networks and crashes force a choice between possibly losing or possibly duplicating a message. You pick at-least-once delivery and make the *effect* happen once via idempotent consumers (dedupe keys, upserts, idempotency keys).
2. A crash or broker outage between commit and publish loses the event (or publishing first can announce an order that rolls back). The **transactional outbox**: write the event in the same transaction, publish it asynchronously, dedupe on the consumer side.
3. **Age of the oldest message / consumer lag in time.** A flat depth of 50,000 at 100 msg/s throughput means every message waits ~500 s.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (why async, delivery semantics, idempotent consumers, retries and the DLQ, backpressure, the outbox pattern, ordering), each with a drill
- [microservices.io: Transactional outbox](https://microservices.io/patterns/data/transactional-outbox.html)
- [AWS SQS: dead-letter queues](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-dead-letter-queues.html)

## Next
→ [006 · Consistency vs availability](../006-consistency-vs-availability/)
