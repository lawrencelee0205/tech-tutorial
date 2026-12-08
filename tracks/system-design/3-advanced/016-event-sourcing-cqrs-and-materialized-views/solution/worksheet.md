# Worksheet: seat inventory for a concert ticketing platform (solution)

One reasonable design. The things to check in your own answer: did you limit event sourcing to the part that earns it, put the aggregate boundary around the invariant, keep invariants out of read views, and plan for lag, rebuilds, schema changes and erasure?

## 1. Is event sourcing worth it here?
a) **Seat inventory and orders: event sourcing is defensible.** History is a real requirement (support's "what happened?", chargeback evidence of who held and bought which seat when), the domain is a sequence of facts (held, expired, paid, sold, refunded), and there are several read models with very different shapes (seat map, my tickets, sales dashboard). The open question is (4): can the team run projections and rebuilds? If not, **state + transactional outbox** plus an append-only `order_history` table is an acceptable answer: you get most of the audit trail and the integration events, and lose the ability to build new views from history you didn't capture.

b) **Venue catalogue: state + CDC.** Edited rarely, CRUD-shaped, no history requirement beyond "who changed the layout" (an audit column or table covers it). CDC streams layout changes into the seat map view.

c) **Customer profiles: plain tables (CDC if other systems need changes).** CRUD, no meaningful history, and putting personal data in an immutable log makes erasure harder (section 6).

Event-sourcing all three "for consistency" is the classic over-application. Say explicitly that the choice is per bounded context.

## 2. Events and aggregates
Two aggregates: **SectionInventory** (`section-{show}-{section}`) and **Order** (`order-{id}`).

| Step | Event | Stream |
|---|---|---|
| Customer picks seats | `SeatsHeld {hold_id, seats, customer_id, expires_at, price_minor, currency}` | Section |
| Checkout starts | `OrderPlaced {order_id, hold_id, amount}` | Order |
| Payment succeeds | `OrderPaid {order_id, payment_id}` | Order |
| Seats become sold | `SeatsSold {hold_id, order_id}` | Section |
| Tickets generated | `TicketsIssued {order_id, ticket_ids}` | Order |
| 10 minutes pass unpaid | `HoldExpired {hold_id}` | Section |
| Refund | `OrderRefunded {order_id, amount}` on Order; `SeatsReleased {seats}` on Section *if* policy resells them | Both |

**Invariant:** a seat is held or sold by at most one hold/order at a time, and only held seats can become sold.

**Boundary: one stream per section** (e.g. ~50 sections of ~1,200 seats). Per show, the stadium on-sale needs ~200 appends/s on average and ~1,000/s in the first minute against a single-stream limit of ~200/s (5 ms each): it fails. Per seat, a 2- or 4-seat hold spans streams and needs a saga to undo partial holds. Per section gives ~4/s average and ~20/s peak per stream. Trade-off: one order can't hold seats in two sections atomically; the product usually accepts "all seats in one section" (that's how most seat maps already work).

Two processes connect the aggregates:
- A **payment process manager** reacts to `OrderPaid` by sending `SellSeats` to the section; if the hold had already expired, it triggers a refund. That race (payment completes at 10:01) is a product decision: a short grace period is common.
- A **hold expiry scheduler** reads a small `holds_by_expiry` view (another read model) and sends `ExpireHold` commands. The command is a no-op if the hold was already sold.

## 3. Estimates
- Events/day: 400,000 × (5 + 2 × 2) = **3.6M/day**, about **42/s** on average. Tiny for any database.
- Size: 3.6M × 500 B = **1.8 GB/day** → **~660 GB/year** → **~4.6 TB over 7 years**, before indexes. Partition the events table by month; old partitions are read only by rebuilds and audits. One Postgres primary is fine.
- Stadium on-sale: 30,000 orders × 6 inventory events (2 for the completed order, 4 for its 2 abandoned holds) = 180,000 appends in 900 s = **200/s** average, **~1,000/s** in the first minute. Including order streams: 270,000 events, ~300/s average, ~1,500/s peak: still small for the store, but **not for one stream**. The constraint is per-aggregate contention, not total throughput.
- Seat map reads: 500,000 / 5 s = **100,000 reads/s**. Serve them from a cache or CDN with a ~1–2 s TTL, not from the database. A 60,000-seat availability map is small (1 bit per seat ≈ 7.5 KB, or a compact JSON per section).
- Rebuild: 3.6M × 730 ≈ **2.6 billion events** / 5,000/s ≈ 525,000 s ≈ **6 days** for one projector. Partition by show (20 workers → ~7 h), and let each view skip event types it doesn't use.

## 4. Read models
a) **Seat map.** Key `show_id`; per section, the status of each seat (free / held / sold). Consumes `SeatsHeld`, `HoldExpired`, `SeatsSold`, `SeatsReleased`, plus the layout from the venue catalogue via CDC. Staleness: **1–3 s is fine**, because the write model rejects a stale click. Published to a cache/CDN after each batch of updates.

b) **My tickets.** Key `customer_id`; rows of `ticket_id, show, seat, status`. Consumes `TicketsIssued`, `OrderRefunded`. Staleness: should look **immediate** to the buyer who just paid (section 5); seconds are fine for everyone else.

c) **Organiser dashboard.** Key `(show_id, day)`; tickets sold, revenue, refunds. Consumes `OrderPaid`, `OrderRefunded` (and `HoldExpired` if abandonment is shown). Staleness: **tens of seconds** is fine; organisers want "live-ish", not exact to the millisecond. Money totals shown to organisers for payouts come from the ledger ([lesson 011](../../011-design-a-payments-system/)), not from this view.

d) **Index table:** `email → [order_id, ...]`, maintained from `OrderPlaced`. Support looks up order IDs, then loads the Order stream (full history) for the "what happened?" question. It holds personal data, so it's part of the erasure plan.

Acceptable alternatives: a search index (Elasticsearch/OpenSearch) instead of the index table if support also searches by name or seat; a single SQL database holding all views if traffic allows. The pattern matters more than the store.

## 5. Consistency
**Empty "My tickets":** with 60 s lag and a 2 s redirect, essentially all 30,000 buyers see an empty page, and some will buy again or call support. Fix in layers: (1) the confirmation page renders the tickets returned by the payment command; (2) the command also returns the event's global position, and "My tickets" waits up to ~2 s for its projector to pass it, then falls back to reading the Order stream; (3) treat 60 s lag as a capacity bug: more projector partitions, batching, alert on lag.

**Stale seat click:** the hold command loads the Section stream, sees the seat is held, and rejects it; the UI says "just taken, pick another" and refreshes the map. **Acceptable**, and normal for ticketing. Reduce how often it happens with a short cache TTL and by pushing seat changes to open pages (WebSocket/SSE) if the product wants it.

**Checking the view in the hold command:** no. The view lags by design, so two buyers would both see the seat free and both holds would succeed: a double sale. Invariants are checked only against the aggregate's own stream (with the expected-version append). Views are for display.

## 6. Change over time
**Old price format: upcast on read.** Keep the stored v1 events unchanged and register an upcaster `SeatsHeld v1 → v2`: `price_minor = round(price × 100)` (never truncate: `int(19.99 × 100)` is 1998), `currency = "EUR"` because the platform only sold in EUR before multi-currency (write that assumption in the code). Snapshots with the old state shape are discarded and rebuilt. Rewriting the event history is the last resort, and unnecessary here.

**Erasure request.** Best design: events carry `customer_id` only, and name and email live in a normal `customers` table that can be deleted. If personal data is already in events: **crypto-shredding**, i.e. those fields are encrypted with a per-customer key and erasure deletes the key, so every copy of the events (store, topics, backups) becomes unreadable. Also delete or anonymise plaintext copies in views (my tickets, the email index table, search indexes), never store plaintext personal data in snapshots, and let backups expire on their documented schedule. **Keep** what the law requires, such as invoices for tax purposes, with the legal basis recorded. Whether crypto-shredding satisfies erasure in your jurisdiction is a question for your DPO and legal team, not the engineer alone.

**"Expired holds per show since launch":** write a new projection that counts `HoldExpired` per show and run it from event 0 (hours to days, section 3). Every hold since launch is in the log, so the answer is exact for the past too. A state-based design would have needed someone to log hold expirations *in advance*; without that, history starts on the day you ship the feature. This is the strongest argument *for* event sourcing in this domain, and it's worth checking how often such questions actually come up before paying its costs everywhere.
