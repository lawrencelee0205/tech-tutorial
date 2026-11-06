# Worksheet: order processing during a flash sale (solution)

## 1. Backlog math
- Throughput: 20 × 100 = **2,000 msg/s**
- Backlog grows by 3,000 − 2,000 = 1,000 msg/s for 7,200 s → **7.2M messages**
- Last message of the sale waits behind 7.2M messages at 2,000/s → **3,600 s = 1 hour**
- Drain rate after the sale: 2,000 − 500 = 1,500/s → 7.2M / 1,500 = **4,800 s = 80 min**
- To keep up: 3,000 / 100 = **30 workers** (plus headroom, say 35–40)
- Stock consumer: 30 workers would push 3,000 writes/s into a DB that handles 2,500. **More workers make it worse** (timeouts, retries, lock contention). Cap that consumer's concurrency at what the DB can take and let the queue absorb the excess: that *is* backpressure. If 1 hour of lag is unacceptable for stock, fix the bottleneck (batch writes, more DB capacity) or reserve stock synchronously at checkout.

Is a 1-hour delay OK? For loyalty points, probably. For confirmation emails, borderline (customers re-order or call support). For stock reservation, risky: you may oversell. **The queue makes delay explicit; the business decides how much is acceptable per consumer.** Give each consumer its own queue/subscription so the slow one doesn't delay the others.

## 2. Make the consumers idempotent
a) **Points:** a duplicate awards 100 instead of 50. In one transaction: `INSERT INTO processed_messages(message_id)` (unique) then update points; a duplicate violates the constraint, roll back and ack. Alternative: an append-only `points_ledger` with a unique `(order_id, reason)` key, and compute the balance from it.

b) **Email:** you can't put the provider in your DB transaction. Record `email_sent(order_id)` and check it first, and pass `order_id` as the provider's idempotency key if supported. A crash *after* sending but *before* recording can still send twice. For a confirmation email that's an acceptable, rare cost; don't over-engineer it.

c) **Stock:** a duplicate could reserve twice. Make the call idempotent by key: `PUT /reservations/{order_id}` (or POST with `Idempotency-Key: order_id`), so the warehouse treats a repeat as the same reservation. If the warehouse API can't do that, push for it: a "reserve" without an idempotency key is a design bug at the boundary.

## 3. Spot the bug
Failure modes:
- Crash, deploy or broker outage after the commit → order exists, **no event**: no email, no stock reserved, silently
- Publish succeeds but the response times out → client retries `POST` → **duplicate order** (separate problem: needs an idempotency key on the API, lesson 003)
- If you swap the order (publish first) → event for an order that may then fail to commit

Fix: **transactional outbox**
```
BEGIN
  INSERT INTO orders ...
  INSERT INTO outbox(event_id, type, payload) VALUES (uuid, 'OrderCreated', ...)
COMMIT
relay (poller or CDC): read unsent outbox rows → publish → mark sent
```
The relay can publish the same row twice (crash before marking sent), so consumers must dedupe on `event_id`, which part 2 already does.

## 4. Retries and the DLQ
- No limit: the poison message is retried forever, burning CPU, spamming logs and, on ordered/partitioned queues (Kafka partitions, SQS FIFO groups), **blocking every message behind it**.
- Backoff: 5 attempts means 4 waits: 1 + 2 + 4 + 8 = **15 s** before the 5th attempt fails and the message moves to the DLQ. In production add jitter, so thousands of failing messages don't retry in lockstep.
- On DLQ arrival: **alert** (DLQ depth > 0 for critical flows), keep the error and stack trace with the message, fix the bug or the data, then **replay** through the normal consumer (which is idempotent, so replaying is safe). Track DLQ age; nobody looks at a DLQ by accident.
- Ordering: parking one message lets later messages for the same order proceed, so "release" could be processed before "reserve". Options: when one message for an entity goes to the DLQ, park all later messages for that entity too; or make the consumer check versions/state (`release` on a non-reserved order is held or rejected). Strict per-entity ordering and "never block" pull against each other; pick per flow.
