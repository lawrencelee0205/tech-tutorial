# Worksheet: design a marketplace payments system (solution)

One reasonable design. The things to check in your own answer: did you treat timeouts as *unknown*, keep the ledger balanced and append-only, and plan for reconciliation?

## 1. Requirements
Functional:
- Charge a buyer's card for an order (through the PSP)
- Full and partial refunds
- Track what each seller is owed; weekly payouts
- Notify the order system and sellers of payment status (events/webhooks)
- Full audit trail of every money movement

Out of scope: storing raw card numbers (the PSP tokenizes cards, keeping us out of most PCI scope), fraud scoring, tax, disputes/chargebacks beyond recording them, multi-currency (phase 2).

Non-functional:
- **Correctness first:** never double-charge, never lose a successful charge, every cent explainable
- **Consistency over availability (CP):** if we can't be sure, refuse or mark pending; don't guess
- **Durability:** zero data loss on failover (synchronous replication)
- **Latency:** dominated by the PSP (p99 3 s); our own overhead < 100 ms
- **Availability:** high (99.95%+), but a short outage beats a wrong charge
- **Auditability:** 7-year retention, immutable history

When they conflict, **correctness wins**. Say so explicitly; it shapes every later decision.

## 2. Estimates
- Payments: 10M / 86,400 ≈ **116/s** average, **~1,160/s** Black Friday peak
- In-flight PSP calls at peak (Little's law): 1,160/s × ~0.5 s average ≈ **~600 concurrent**, more when the PSP slows down. Use async I/O or a large, bounded pool with timeouts.
- Ledger: 10M × 8 = **80M rows/day** × 200 B = **16 GB/day** → ~5.8 TB/year → **~41 TB over 7 years**. Peak synchronous ledger writes: 1,160 × 3 = **~3,500 rows/s** (settlement/payout entries come in daily batches).
- Unknown outcomes: 0.1% × 10M = **10,000 payments/day**. That's far too many for humans; resolution must be automated, with humans only for leftovers.
- Scaling: ~1,200 tx/s and ~3,500 inserts/s fit a single well-tuned Postgres primary. Storage grows to tens of TB: **partition ledger tables by month** and archive old partitions. The real concerns are **correctness under failure** and one **hot account** (section 7), not raw throughput. Don't shard on day one.

## 3. API
```
POST /v1/payments
  Idempotency-Key: 5b1e...           (required)
  { "order_id": "o_981", "merchant_id": "m_42", "amount": 10000, "currency": "EUR",
    "payment_method": "pm_tok_..." }  (a PSP token, never a card number)
  → 201 { "id": "pay_123", "status": "succeeded" }
  → 402 { "id": "pay_123", "status": "failed", "decline_code": "insufficient_funds" }
  → 202 { "id": "pay_123", "status": "pending" }      (PSP timed out: outcome unknown)
  → 409 same key still in progress; 422 same key, different body

GET  /v1/payments/{id}                  → current status + history
POST /v1/payments/{id}/refunds          Idempotency-Key required, { "amount": 4000 }
Webhooks to the order service: payment.succeeded / payment.failed / refund.succeeded (with event IDs)
```
`amount` is an integer in minor units. Callers poll `GET` or wait for the webhook to resolve `pending`.

## 4. Data model
```
payments          id | merchant_id | order_id | amount BIGINT | currency | status | psp_reference
                  | created_at | updated_at | version (optimistic locking)
payment_events    payment_id | from_status | to_status | reason | at            (append-only audit)
idempotency_keys  PK(merchant_id, key) | request_hash | status | response_code | response_body | created_at
psp_webhook_events PK(psp_event_id) | payload | processed_at                       (webhook dedupe)
accounts          id | type (asset/liability/revenue/expense) | owner | currency
ledger_transactions id | payment_id | type (charge/settlement/refund/payout) | created_at
                  UNIQUE(payment_id, type, ...)                                     (no double booking)
ledger_entries    id | transaction_id | account_id | direction (D/C) | amount BIGINT | currency
                  (append-only: no UPDATE/DELETE grants; Σ debits = Σ credits per transaction)
```
Postgres (ACID, constraints, transactions); a synchronous standby for zero data loss. Status changes use `UPDATE ... WHERE id = ? AND status = 'PENDING'` (compare-and-set), so two workers can't both finalize a payment.

## 5. High-level architecture
```
 order service ─POST /v1/payments─▶ [ payments API ] ──1 tx──▶ [ Postgres: payments, idempotency, ledger, outbox ]
                                           │                              ▲          │
                                           │ 2. charge (idem key = pay_id)│          │ outbox relay
                                           ▼                              │          ▼
                                       [ PSP ] ──── webhooks ──▶ [ webhook handler ]  [ Kafka ] ─▶ order service,
                                           ▲                     (dedupe by event id)            notifications
                                           │ status queries
                                  [ unknown-state resolver ]  (every few min: UNKNOWN/PENDING older than N s)

 nightly:  PSP settlement report ─┐
           bank statement ────────┼─▶ [ reconciliation job ] ─▶ matched ✓ / mismatches ─▶ [ ops review queue ]
           our ledger ────────────┘
 weekly:   [ payout job ] ─▶ ledger entries + bank transfer instructions
```

## 6. Deep dives
**a) Idempotent request flow**
1. `INSERT INTO idempotency_keys (merchant, key, request_hash, status='in_progress')`. Unique violation → look up the row: finished → return the stored response; in progress → `409`; different hash → `422`.
2. Same transaction: insert `payments` row `CREATED`; commit.
3. Set `PENDING`, call the PSP with `pay_123` as the PSP's idempotency key and a timeout (e.g. 10 s).
4. Success/decline → one transaction: status → `SUCCEEDED`/`FAILED`, ledger entries (on success), outbox event, store the response in the idempotency row.
5. Timeout/connection reset → status `UNKNOWN`, respond `202 pending`. The resolver queries the PSP by reference (or the webhook arrives) and finishes step 4. Retrying the PSP call is also safe *because* of the PSP idempotency key.
6. A client retry with the same key during any of this gets `409` or the stored final response, never a second charge.

Keep idempotency rows at least as long as clients may retry (24 h is common; ~10 GB/day at ~1 KB each, so a week's retention is ~70 GB, fine).

**b) Ledger entries** (cents)

1. Payment of €100.00, 3% fee:

| Account | D | C |
|---|---|---|
| PSP receivable | 10,000 | |
| Merchant payable (m_42) | | 9,700 |
| Platform fee revenue | | 300 |

2. PSP settles, minus its €1.70 fee:

| Account | D | C |
|---|---|---|
| Bank cash | 9,830 | |
| PSP fee expense | 170 | |
| PSP receivable | | 10,000 |

(9,830 + 170 = 10,000; PSP receivable is now back to 0 for this payment.)

3. €40.00 partial refund with proportional fee return (3% of 4,000 = 120):

| Account | D | C |
|---|---|---|
| Merchant payable (m_42) | 3,880 | |
| Platform fee revenue | 120 | |
| PSP receivable (PSP deducts it from the next settlement) | | 4,000 |

After step 3: **seller payable = 9,700 − 3,880 = 5,820 (€58.20)**; **platform fee revenue = 300 − 120 = 180 (€1.80)**, which is 3% of the remaining €60. The PSP typically keeps its €1.70, so the platform's net on this order is €1.80 − €1.70 = €0.10. Whether the platform or the seller absorbs PSP fees on refunds is a *business* decision; the ledger just makes it visible. If the seller had already been paid out, their payable goes negative and is recovered from the next payout, which is again a policy decision for finance, not the engineer.

**c) Where "exactly-once" can break**

| Hop | Failure | Guard |
|---|---|---|
| Client → API | Retry after timeout | Idempotency key + request hash |
| API → PSP | Retry after timeout | PSP idempotency key = our payment ID; `UNKNOWN` state, never "assume failed" |
| PSP → us (webhook) | Delivered twice, out of order | Dedupe by PSP event ID; state machine ignores invalid transitions (`FAILED` after `SUCCEEDED`) |
| Resolver vs webhook | Both finalize at once | Compare-and-set on status; ledger `UNIQUE(payment_id, type)` |
| Us → order service | Event lost on crash | Transactional outbox (lesson 005); consumers dedupe |
| Payout → bank | Payout file sent twice | Payout batch IDs, one ledger transaction per payout, bank-side reference checks |

**d) Reconciliation**
- Daily: match our ledger ↔ PSP settlement report by `psp_reference` and amount; PSP payouts ↔ bank statement.
- Mismatch types: *in PSP, not ours as succeeded* (a lost success: fix the payment and ledger, alert, probably a resolver bug); *ours succeeded, not in PSP* (we think we charged but didn't: stop fulfilment, investigate); *amount differs* (fees, FX, partial captures); *timing* (settled tomorrow: carry over, don't alert).
- Automated matching for the vast majority, a review queue for the rest, and a metric with an alert threshold (mismatch rate, total unexplained amount). Corrections are new ledger entries with a reason.

## 7. Bottlenecks and trade-offs
- **Hot accounts:** *platform fee revenue* and *PSP receivable* get an entry from **every** payment. A running-balance row updated per entry means ~1,160 row-locked updates/s at peak on one row, so payments serialize behind the lock. Fixes: don't maintain a synchronous balance for those accounts (compute from entries + periodic snapshots), or split into N sub-accounts (`fee_revenue#0..#15`) and sum on read.
- **PSP dependency:** a slow PSP fills connection pools and threads; use timeouts, bulkheads, and a circuit breaker that returns "try again shortly" quickly.
- **Trade-offs made:** CP over availability; `202 pending` (honest, more client complexity) over a fast but possibly wrong answer; a relational DB (constraints, transactions) over a more scalable store; a nightly reconciliation that finds problems up to a day late.

## 8. What changes at 10×
100M payments/day → ~1,160/s average, **~11,600/s** peak; ~35,000 synchronous ledger rows/s at peak; ~58 TB/year of ledger data.
- **Shard the ledger**, keyed so one transaction's entries land on one shard (e.g. by `payment_id`), keeping each transaction atomic. Account balances then come from streaming aggregation across shards rather than one table scan; hot accounts are split as above.
- **Second PSP** for availability and cost: route by country, card type, price. Critical rule: **never retry a payment on PSP B while it's `UNKNOWN` at PSP A**: that's a double charge. Resolve first, then fail over.
- **Multi-currency:** separate accounts per currency; FX conversions are explicit ledger transactions with the rate recorded.
- **Multiple countries:** data residency may force regional deployments; each region keeps its own ledger, and reconciliation crosses them.
- Reconciliation and finance tooling become their own team. At this scale, the system that *finds* errors matters as much as the one that prevents them.
