# Worksheet: an event-driven checkout (solution)

One reasonable design. The things to check in your own answer: did you separate commands from events, give every reversible step a compensation, find the point of no return, and plan for duplicates, out-of-order delivery and a human who has to debug it?

## 1. Messages
One possible set, for the orchestrated version (the choreographed version has only the events):

| Message | Command / event | Publisher | Owner | Consumers |
|---|---|---|---|---|
| `OrderPlaced` | Event | Order | Order | Orchestrator, analytics, email |
| `ReserveStock` / `ReleaseStock` | Command | Orchestrator | Inventory | Inventory |
| `StockReserved` / `StockUnavailable` | Event (reply) | Inventory | Inventory | Orchestrator |
| `AuthorizePayment` / `VoidAuthorization` | Command | Orchestrator | Payment | Payment |
| `PaymentAuthorized` / `PaymentDeclined` | Event (reply) | Payment | Payment | Orchestrator, fraud analytics |
| `CreateShipment` / `CancelShipment` | Command | Orchestrator | Shipping | Shipping |
| `ShipmentCreated` / `AddressRejected` | Event (reply) | Shipping | Shipping | Orchestrator |
| `OrderConfirmed` / `OrderCancelled` | Event | Order | Order | Email, analytics, support tools |

Every envelope carries: a unique **message ID** (for dedupe), **type and schema version**, **source** service, **timestamp**, the **entity key** (`order_id`, used for partitioning), a **correlation ID** (the saga or order ID, the same on every message in the flow), a **causation ID** (the message that caused this one), and **trace context** (`traceparent`). CloudEvents is a ready-made standard for these fields.

## 2. Estimates
- Orders: 500,000 / 86,400 ≈ **6/s** average; × 20 ≈ **~116/s** (call it ~120) at the sale peak.
- Messages: × 8 ≈ **~50/s** average, **~900/s** peak. Any mainstream broker handles that on small hardware, so the broker is **not** the concern. The concerns are slow consumers, hot keys and failure handling.
- Payment in flight (Little's law): 116/s × 0.4 s ≈ **~46** concurrent at p50; if the PSP slows to p99 for everyone, 116 × 3 s ≈ **~350**. Size Payment's concurrency (and the PSP's rate limit) for the slow case, not the median.
- Inventory: 116/s × 25 ms ≈ **2.9 consumer-seconds per second**, so at least 3 busy consumers; run ~6 for headroom.
- Hot product, partitioned by product ID: 40% of 116/s ≈ **46/s** land on one partition, which one consumer serves at most 1 / 25 ms = **40/s**. The backlog grows by ~6/s, so ~**23,000 messages** after the hour and roughly **9–10 minutes** of lag. Every other product hashed to that partition waits too. Fix: don't partition reservations by product at all. An atomic conditional update (`UPDATE stock SET available = available - 1 WHERE sku = $1 AND available >= 1`) needs no message ordering, so key by `order_id` and let competing consumers run in parallel. (Splitting the hot product's stock into N buckets is an acceptable alternative.)
- Compensations per day: declines 3% ≈ **15,000** (release stock, cancel order), stock-outs 1% ≈ **5,000** (cancel; plus a void if payment ran first), address rejections 0.2% ≈ **1,000** (void, release, cancel). About **21,000 per day**: compensation is a normal path, not an edge case, and needs the same testing and monitoring as the happy path.

## 3. Choreography
```
Order ─OrderPlaced─▶ Inventory ─StockReserved─▶ Payment ─PaymentAuthorized─▶ Shipping ─ShipmentCreated─▶ Order
                                                                                       (Order marks it CONFIRMED)
```
Payment declined: Payment publishes `PaymentDeclined`. **Inventory** must subscribe to release the stock, and **Order** must subscribe to cancel the order. Address rejected: Shipping publishes `AddressRejected`, and now Payment (void), Inventory (release) and Order (cancel) all subscribe to it. Every new failure event adds subscriptions in several services, and the full flow is written down nowhere.

Fraud check: Fraud subscribes to `StockReserved` and publishes `FraudCleared`/`FraudRejected`; **Payment** must switch from `StockReserved` to `FraudCleared`; Inventory and Order must handle `FraudRejected`. That's four services changed for one new step.

## 4. Orchestrated saga

| # | Service | Action | Compensation | Type |
|---|---|---|---|---|
| 1 | Order | Create order `PENDING` | Mark `CANCELLED`, notify customer | Compensatable |
| 2 | Inventory | Reserve stock (with a 15-min expiry as a safety net) | Release reservation | Compensatable |
| 3 | Payment | Authorize card | Void authorization | Compensatable |
| 4 | Shipping | Validate address and book carrier | Cancel booking | Compensatable |
| 5 | Order | Mark `CONFIRMED`, email the customer | (none) | **Pivot** |
| 6 | Payment / Shipping | Capture at dispatch, ship, send invoice | (none: must eventually succeed) | Retriable |

Order: steps that are likely to fail and cheap to undo go first, the pivot goes last among the uncertain steps, and after the pivot only retriable steps remain. Problems after the pivot (a lost parcel) are handled as new business processes (refund, reship), not saga compensations.

Stock before payment is a good default: a reservation is an internal row that's free to release, and the customer is never charged (or shown a card hold) for something out of stock. Authorizing first is **also acceptable** if stock is plentiful and declines dominate, because it avoids holding scarce stock for failing cards. Either way, state the reason.

```
PENDING ─▶ RESERVING ─▶ AUTHORIZING ─▶ BOOKING ─▶ CONFIRMED ─▶ (capture/ship, retried)
              │              │             │
              ▼              ▼             ▼
         CANCELLING ◀───────────────────────  (run compensations for completed steps, newest first)
              │
              ▼
          CANCELLED          (+ COMPENSATION_FAILED ─▶ human queue)
```
The orchestrator stores one row per order: current state, completed steps, deadline, attempt counts. Every transition is a compare-and-set, as for payments in lesson 011.

## 5. Failure cases
a) **Declined:** orchestrator sends `ReleaseStock`, then marks the order `CANCELLED`. The customer sees "payment declined, try another card". Offering a retry with a new card can reuse the order and the reservation if the reservation hasn't expired.

b) **Inventory down 10 min:** `ReserveStock` commands wait in the queue (at-least-once, nothing is lost). The orchestrator has a deadline per step (say 2 min for the customer-facing wait); after it, the checkout page switches to "we'll email you" and the saga keeps waiting until an overall deadline (say 30 min), then cancels. At peak that's ~70,000 queued orders to drain afterwards: scale consumers and watch the PSP's limits, because they all hit Payment next.

c) **Address rejected:** compensate in reverse: void the authorization, release stock, cancel the order, and ask the customer to fix the address. A product decision: hold the order and ask for a new address instead of cancelling. Both are acceptable; the second saves the sale but holds stock and a card authorization longer.

d) **Void fails:** compensations must be **retriable and must not fail for business reasons**. Retry with backoff using the same idempotency key; the order stays `CANCELLING`; after a deadline it goes to `COMPENSATION_FAILED` and a human queue. Meanwhile the customer sees a card hold that will expire on its own (authorizations lapse after days), so tell them that.

e) **Duplicate `StockReserved`:** the orchestrator dedupes by message ID, and its state check (`WHERE state = 'RESERVING'`) makes the second copy a no-op.

f) **Cancel before reserve:** sagas have no isolation, so Inventory may see `ReleaseStock` for a reservation that doesn't exist yet. Inventory records a "cancelled" marker for order 981 so a late `ReserveStock` is rejected. With orchestration this is simpler: the orchestrator moves 981 to `CANCELLING` and, when `StockReserved` arrives, releases it.

## 6. Decisions
a) **Orchestration** for the checkout: five steps with compensations, deadlines and customer-visible states are easier to read, change and debug in one place, and the fraud step becomes a one-place change. Keep **events** for the edges: `OrderConfirmed` and `OrderCancelled` are published for email, analytics and loyalty, which subscribe without the orchestrator knowing them. Choreography is a reasonable answer for a team that already runs it well, if it can show how it answers (e) below.

b) **Claim check:** Shipping writes the PDF to object storage and publishes `InvoiceIssued { order_id, invoice_url, sha256, size }`. Keep the object at least as long as the longest consumer lag and replay window. The invoice is a legal document anyway, so it lives in durable storage, not in the broker.

c) **Async request-reply:** `POST /orders` returns `202 Accepted` with `Location: /orders/981`. The page polls (with `Retry-After`, ~1 s) for a few seconds; most orders finish in ~1 s (dominated by the PSP). After ~10 s the page stops waiting and says "we'll email you". Push (SSE/WebSocket) is an acceptable alternative.

d) The rename is a **breaking change**: old consumers read `amount` and would get nothing. Add `amount_minor` and `currency` as new fields, keep publishing `amount` with the same meaning, migrate consumers, and remove `amount` only when the schema registry and consumer list show nobody reads it (or publish `PaymentAuthorized` v2 alongside v1). Adding `currency` alone is safe if it is optional with a default.

e) A **saga state table** queryable by `order_id` (current step, history, deadlines, last error), the **correlation ID** in every log line, **trace context** propagated through message headers so one trace spans all four services, and dashboards for consumer lag (in seconds), DLQ depth, and saga instances per state and age. Alert on "orders in `RESERVING` for more than 5 minutes", not just on errors.
