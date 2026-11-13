# 005 · Deep dive: Queues and async processing

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a short written design or calculation extending `exercise/worksheet.md` (the flash sale: 3,000 orders/s, 20 workers, email, points and stock consumers). Each drill has a **Check** block with expected answers and criteria.

Throughput and latency figures are **approximate**. Broker behaviour is described for Amazon SQS, Apache Kafka and RabbitMQ; check the current docs of the broker you actually use. SQL is PostgreSQL.

Contents:
1. [Why async](#1-why-async)
2. [Delivery semantics](#2-delivery-semantics)
3. [Idempotent consumers](#3-idempotent-consumers)
4. [Retries and the dead-letter queue](#4-retries-and-the-dead-letter-queue)
5. [Backpressure](#5-backpressure)
6. [The dual-write problem and the outbox pattern](#6-the-dual-write-problem-and-the-outbox-pattern)
7. [Ordering](#7-ordering)

---

## 1. Why async

### Latency and availability both compound
A synchronous request is as slow as the **sum** of its sequential calls and only as available as the **product** of their availabilities. Five dependencies at 99.9% each give roughly 0.999^5 ≈ 99.5%: about 3.6 hours of failure a month instead of 43 minutes. Moving a call behind a queue removes it from both calculations for the user's request.

### What must stay synchronous
Ask, for each step: does the user's next screen depend on its result, or would doing it later break a business rule?

| Usually synchronous | Usually async |
|---|---|
| Validating input, saving the order | Emails, push notifications |
| Charging a card (the user needs the outcome) | Analytics, search indexing |
| Checks whose failure must block the action (stock, fraud, when overselling is unacceptable) | Invoices, PDFs, thumbnails |
| | Loyalty points, recommendations |

### Queue vs log
- **Queue** (SQS, RabbitMQ): each message goes to one consumer and is deleted once acknowledged. Good for distributing work.
- **Log** (Kafka): messages are appended and kept for a retention period; each consumer group tracks its own position (offset). Several independent consumers can read the same stream, and you can replay history.

### Gotcha: async moves failures, it doesn't remove them
The user sees "Order placed" while the email might fail an hour later. Someone must own those failures: monitoring, retries, and a way to tell the customer when something did not happen.

**Drill:** the worksheet's checkout currently does everything inline: save order (**20 ms**), reserve stock (**150 ms**), award points (**50 ms**), send email (**300 ms**), generate invoice PDF (**2 s**). Each external dependency is **99.9%** available. (a) What are the latency and availability of checkout now (count the four calls after the save)? (b) Which steps would you move behind the queue, and what are the new latency and availability? (c) What new failure must you now handle for the steps you moved?

<details>
<summary>Check</summary>

- (a) 20 + 150 + 50 + 300 + 2,000 = **~2.5 s**; availability ≈ 0.999^4 ≈ **99.6%**.
- (b) Moving points, email and invoice leaves save + stock: **~170 ms**, ≈ **99.9%**. Moving stock too gives ~20 ms but risks overselling (worksheet part 1 discussion). Either is fine if you state the trade-off.
- (c) Work that silently never happens: you need consumer monitoring, DLQ alerts and a way to tell the customer (section 4).

</details>

---

## 2. Delivery semantics

### How "at-least-once" is built
The broker hands a message to a consumer and waits for an acknowledgement:
- **SQS**: a received message becomes invisible for the **visibility timeout** (30 s by default, up to 12 hours). If the consumer doesn't delete it in time, it reappears for another consumer.
- **RabbitMQ**: unacknowledged messages are redelivered when the consumer's channel or connection closes. `prefetch` (basic.qos) limits how many unacked messages a consumer holds.
- **Kafka**: the consumer commits an offset. Messages after the last committed offset are read again after a crash or rebalance.

Each of these produces **duplicates** in normal operation, not just in disasters.

### Where "exactly-once" features stop
- **SQS FIFO** queues deduplicate messages with the same deduplication ID sent within a 5-minute window.
- **Kafka** has an idempotent producer and transactions that give exactly-once *read-process-write* between Kafka topics.

Neither covers a side effect outside the broker: a database row, an email, an HTTP call. Those still need an idempotent consumer (section 3).

### Gotcha: processing slower than the timeout
If processing sometimes takes longer than the visibility timeout (or Kafka's `max.poll.interval.ms`), the message is redelivered **while the first consumer is still working on it**. Now two consumers run the same message concurrently. Set the timeout above p99 processing time, or extend it while working (SQS `ChangeMessageVisibility`).

**Drill:** the stock consumer runs on SQS with the default 30 s visibility timeout. During the sale the warehouse API slows down and **0.5%** of messages take **45 s** to process. Consumers handle **2,000 msg/s**. (a) How many messages per second are delivered a second time while still in progress? (b) What can go wrong if the stock consumer is *not* idempotent? (c) Give two fixes.

<details>
<summary>Check</summary>

- (a) 2,000 × 0.5% = **~10 msg/s** redelivered, each processed twice concurrently.
- (b) Double reservations: stock looks lower than it is, and you may refuse real orders. Also extra load on an already slow warehouse API, which makes more messages slow (a feedback loop).
- (c) Any two of: raise the visibility timeout above p99 (for example 2–5 min); heartbeat with `ChangeMessageVisibility`; make the reservation idempotent by `order_id` (worksheet 2c); put a timeout on the warehouse call shorter than the visibility timeout.

</details>

---

## 3. Idempotent consumers

### The dedupe table, concretely
```sql
CREATE TABLE processed_messages (
    consumer     text        NOT NULL,
    message_id   uuid        NOT NULL,
    processed_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (consumer, message_id)
);

BEGIN;
INSERT INTO processed_messages (consumer, message_id)
VALUES ('points', $1)
ON CONFLICT DO NOTHING;
-- if 0 rows were inserted: duplicate → ROLLBACK, then ack the message
UPDATE customers SET points = points + 50 WHERE id = $2;
COMMIT;
-- ack only after COMMIT
```

The `consumer` column lets several consumers share the table without blocking each other's message IDs. Checking the affected row count of the `INSERT` (rather than catching a constraint error) keeps the transaction usable.

### Choosing the dedupe key
- **Message ID** from the producer: works if the producer reuses it on resend. The outbox `event_id` is ideal.
- **Business key**: `(order_id, 'points_awarded')`. Works even if the same fact is published twice with different message IDs. Often the safer choice.

### Keeping the table bounded
Duplicates arrive within a bounded window (redelivery, replays from the DLQ). Delete rows older than that window, plus a margin. With a business-key design (a ledger row per order), the "dedupe" rows are real data and stay.

### Gotcha: idempotent is not the same as commutative
Idempotency handles duplicates. It does not handle **reordering**: `OrderCancelled` arriving before `OrderCreated` (section 7). Handle both.

**Drill:** extend the points consumer (worksheet 2a). A new event `OrderCancelled` must take back the 50 points. (a) Design a `points_ledger` table whose keys make both events idempotent. (b) Write how the customer's balance is computed. (c) The sale produces **3,000 msg/s for 2 hours** on top of 500 msg/s normally. If you used `processed_messages` instead, with a **7-day** dedupe window and ~60 bytes per row including index, roughly how big does it get?

<details>
<summary>Check</summary>

- (a) Example: `points_ledger(customer_id, order_id, reason, delta, created_at)` with `PRIMARY KEY (order_id, reason)`, `reason IN ('order_placed', 'order_cancelled')`, deltas +50 and −50. A duplicate violates the key and is skipped.
- (b) `SELECT sum(delta) FROM points_ledger WHERE customer_id = $1`, or a cached balance column updated in the same transaction as the ledger insert.
- (c) Normal: 500 × 86,400 × 7 ≈ 302M rows; sale adds 2,500 × 7,200 = 18M. ~320M × 60 B ≈ **~19 GB**. Manageable, but it shows why you purge old rows (or partition the table by day and drop old partitions).

</details>

---

## 4. Retries and the dead-letter queue

### Backoff with jitter
Exponential backoff spaces retries out; **jitter** stops thousands of failed messages retrying at the same instant. A common form, "full jitter":

```
sleep = random_between(0, min(cap, base × 2^attempt))
```

AWS's architecture blog compares variants; full jitter performs well and is simple.

### Not every error deserves a retry
| Error | Example | Action |
|---|---|---|
| Transient | timeout, `503`, connection reset | retry with backoff |
| Rate limited | `429` | retry after `Retry-After` |
| Permanent (bad data) | malformed address, validation failure | **send to the DLQ at once**; retrying won't help |
| Dependency outage | warehouse down for 10 minutes | pause or slow the consumer; don't burn through attempts |

Classifying errors is the difference between a DLQ of real bugs and a DLQ full of outage noise.

### Broker mechanics
- **SQS**: a redrive policy moves a message to the DLQ after `maxReceiveCount` receives. Backoff comes from the visibility timeout. SQS also supports redriving messages from the DLQ back to the source queue.
- **RabbitMQ**: rejected or expired messages can be routed to a dead-letter exchange.
- **Kafka**: no built-in DLQ for consumers; you publish failures to a separate topic yourself (some frameworks do this for you). A consumer that keeps failing on one message stalls its whole partition.

### Gotcha: an outage turns into a DLQ flood
With short backoff, a 10-minute dependency outage exhausts every message's attempts. The DLQ fills with healthy messages, and someone must replay them all. Detect outages (many failures across messages) and stop consuming, like a circuit breaker, instead of failing messages one by one.

**Drill:** the worksheet's policy is 5 attempts with waits of 1, 2, 4 and 8 s. The warehouse API is down for **10 minutes** while the stock consumer handles **2,000 msg/s**. (a) Roughly how many messages land in the DLQ? (b) Redesign the policy so a 10-minute outage puts almost nothing in the DLQ, while a malformed message still lands there within seconds. (c) What does replaying the DLQ require from the consumer?

<details>
<summary>Check</summary>

- (a) Every message gives up after ~15 s, so nearly all messages of the outage go there: 2,000 × 600 ≈ **~1.2M messages**.
- (b) Permanent errors go to the DLQ immediately (or after 1–2 attempts). Transient errors get backoff with a cap of minutes and more attempts, or a circuit breaker that pauses consumption when the failure rate across messages is high; messages stay in the main queue meanwhile. Answers must separate the two error classes.
- (c) The consumer must be **idempotent** (section 3), and replay should be rate-limited so it doesn't overload the recovering warehouse.

</details>

---

## 5. Backpressure

### Measure lag in time
Queue depth alone tells you nothing without throughput. Use Little's Law (lesson 001):

```
wait for the newest message ≈ backlog / consumer throughput
```

Brokers expose this directly in some form: SQS has `ApproximateAgeOfOldestMessage`; for Kafka you compute lag in offsets per partition and convert it to time using throughput or message timestamps. Alert on **age**, with thresholds set per consumer from the business's tolerance.

### Options when producers outrun consumers
1. **Scale consumers**, if the bottleneck is the consumers themselves. Autoscalers can scale on queue length or lag (for example, KEDA on Kubernetes).
2. **Cap consumer concurrency** at what the downstream can take. The queue absorbs the excess; this is backpressure working as intended.
3. **Batch**: one write of 100 rows is much cheaper than 100 writes.
4. **Slow the producers**: return `429`/`503` at the API, or block when a bounded queue is full.
5. **Shed or defer low-priority work**: separate queues per priority so analytics never delays stock.

### Concurrency from the downstream's limit
```
max useful consumer concurrency ≈ downstream capacity × time per call
```
A database that handles 2,500 writes/s at ~20 ms each supports ~50 concurrent writers. More just queue inside the database, adding lock contention and timeouts.

**Drill:** during the sale, the backlog grows by **1,000 msg/s** (3,000 in, 2,000 out). (a) After how many minutes does the oldest message reach **5 minutes** of age? (b) A depth alert fires at **100,000 messages**. When does it fire, and why is it a worse signal? (c) The stock consumer writes to a DB at 2,500 writes/s, ~20 ms each. What concurrency cap do you set, and what throughput does that give with 20% headroom?

<details>
<summary>Check</summary>

- (a) Wait ≈ backlog / 2,000. 300 s of wait means a backlog of 600,000, reached after 600,000 / 1,000 = **600 s = 10 minutes**.
- (b) After **100 s**, when the wait is only ~50 s. Depth doesn't change meaning with throughput: the same 100,000 means 50 s at 2,000/s or 17 minutes at 100/s. Age is what users feel.
- (c) 2,500 × 0.02 = 50 concurrent writes at saturation; with 20% headroom cap at **~40**, giving **~2,000 writes/s**.

</details>

---

## 6. The dual-write problem and the outbox pattern

### The outbox table
```sql
CREATE TABLE outbox (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    event_id     uuid        NOT NULL UNIQUE,
    aggregate_id bigint      NOT NULL,          -- e.g. order_id, used as the partition key
    type         text        NOT NULL,
    payload      jsonb       NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now(),
    published_at timestamptz
);
CREATE INDEX outbox_unpublished ON outbox (id) WHERE published_at IS NULL;
```

### Relay option 1: polling
```sql
BEGIN;
SELECT id, event_id, aggregate_id, type, payload
FROM outbox
WHERE published_at IS NULL
ORDER BY id
LIMIT 500
FOR UPDATE SKIP LOCKED;
-- publish each row to the broker, then:
UPDATE outbox SET published_at = now() WHERE id = ANY($1);
COMMIT;
```

`SKIP LOCKED` lets several relay instances run without picking the same rows. The cost: a crash after publishing but before `COMMIT` republishes the batch (duplicates, which consumers handle), and parallel relays can publish events out of `id` order. If per-entity order matters, run one relay per partition of `aggregate_id`.

### Relay option 2: change data capture (CDC)
A tool such as Debezium reads the database's write-ahead log and publishes inserted outbox rows. No polling queries, lower latency, and log order is preserved. The cost: more infrastructure, and it depends on the database's logical replication settings.

### Keep the outbox small
Delete published rows after a short time, or partition the table by day and drop old partitions. An ever-growing outbox makes the polling query slower and slower.

**Drill:** size the outbox for the flash sale. Events are **~1 KB**, produced at **3,000/s for 2 hours**. (a) How much outbox data is written during the sale? (b) A single poller fetches up to **500 rows every 100 ms**. What is its maximum throughput, and is it enough? (c) What is the average extra delay the poller adds to each event? (d) Which cleanup policy would you choose, and why?

<details>
<summary>Check</summary>

- (a) 3,000 × 1 KB × 7,200 ≈ **~21.6 GB** (plus indexes and WAL).
- (b) 500 / 0.1 s = **5,000 events/s** > 3,000. Enough, with headroom, if publishing a batch takes well under 100 ms.
- (c) About half the poll interval: **~50 ms** on average, up to ~100 ms.
- (d) Delete published rows after, say, an hour; or daily partitions dropped after a day or two (cheaper than mass `DELETE`, no table bloat). Either is fine with a reason.

</details>

---

## 7. Ordering

### Order exists only within a partition
- **Kafka**: order is guaranteed within a partition. Messages with the same key go to the same partition (with the default partitioner and a fixed partition count).
- **SQS FIFO**: order within a message group ID.
- **SQS standard**: best-effort ordering only.

Parallelism is capped by the number of partitions: in a Kafka consumer group, each partition is read by one consumer at a time, so 12 partitions means at most 12 busy consumers.

### Choosing the key
Key by the entity whose events must stay in order (`order_id`). A coarser key (`customer_id`) keeps more events in order but concentrates load: one huge customer becomes a hot partition. Changing the number of partitions later remaps keys, so pick a count with room to grow.

### Tolerate disorder anyway
Ordering breaks during retries, DLQ replays and when events come from different producers. Consumers should check state or version numbers:

```sql
UPDATE reservations
SET status = 'released', version = $2
WHERE order_id = $1 AND version < $2;     -- ignore stale or duplicate events
```

**Drill:** the flash sale's `OrderCreated` stream runs at **3,000 msg/s**, and one consumer instance processes **100 msg/s**. (a) What is the minimum number of Kafka partitions so consumers can keep up, and what would you choose? (b) Which key, and why not `customer_id`? (c) A `StockRelease` event for an order arrives before its `StockReserve` (it was replayed from the DLQ out of order). What should the consumer do?

<details>
<summary>Check</summary>

- (a) 3,000 / 100 = **30** consumers, so **≥ 30 partitions**. Choose more (for example 48–64) for growth and headroom, since adding partitions later remaps keys.
- (b) `order_id`: per-order order is what the warehouse needs, and it spreads load evenly. `customer_id` could create a hot partition for a large reseller account.
- (c) Don't apply it blindly. Record it or hold it (park until the reservation exists, or store a "released" marker so a later `StockReserve` for that order is ignored or immediately released). Version or state checks, not arrival order, decide.

</details>

---

## Further reading
- [microservices.io: Transactional outbox](https://microservices.io/patterns/data/transactional-outbox.html)
- [AWS SQS docs: Visibility timeout](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-visibility-timeout.html)
- [AWS SQS docs: Dead-letter queues](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-dead-letter-queues.html)
- [AWS Architecture Blog: Exponential backoff and jitter](https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/)
- [Apache Kafka documentation](https://kafka.apache.org/documentation/)
- [Debezium: Outbox event router](https://debezium.io/documentation/reference/stable/transformations/outbox-event-router.html)
- [PostgreSQL docs: SELECT, the locking clause (`SKIP LOCKED`)](https://www.postgresql.org/docs/current/sql-select.html#SQL-FOR-UPDATE-SHARE)

Back to [the lesson](README.md).
