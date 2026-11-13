# 011 · Deep dive: Design a payments system

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small design or estimation task that extends `exercise/worksheet.md` (the marketplace payments system). Write your answer on paper or under a "Drills" heading in your copy of the worksheet, then check it against the criteria given with the drill (expected numbers are included where there is one right answer).

All latency and throughput figures below are approximate, order-of-magnitude values. SQL snippets use PostgreSQL syntax. This is a design exercise, not accounting or legal advice: real systems involve finance and compliance teams.

Contents:
1. [Idempotency keys](#1-idempotency-keys)
2. [Payments as state machines](#2-payments-as-state-machines)
3. [The double-entry ledger](#3-the-double-entry-ledger)
4. [Exactly-once from at-least-once](#4-exactly-once-from-at-least-once)
5. [Reconciliation](#5-reconciliation)
6. [Consistency and durability](#6-consistency-and-durability)

---

## 1. Idempotency keys

### The table
```sql
CREATE TABLE idempotency_keys (
    merchant_id   bigint      NOT NULL,
    key           text        NOT NULL,
    request_hash  bytea       NOT NULL,          -- hash of method, path and body
    status        text        NOT NULL CHECK (status IN ('in_progress', 'completed')),
    locked_until  timestamptz,                   -- lease for the in-progress worker
    response_code int,
    response_body jsonb,
    created_at    timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (merchant_id, key)
);

-- Claim the key. One row back: we own it. No row: someone already used it.
INSERT INTO idempotency_keys (merchant_id, key, request_hash, status, locked_until)
VALUES ($1, $2, $3, 'in_progress', now() + interval '30 seconds')
ON CONFLICT (merchant_id, key) DO NOTHING
RETURNING created_at;
```

Scope the key per merchant (or per API key): two merchants generating the same UUID must not collide.

### Decision table on a repeated key

| Stored row | Same request hash? | Response |
|---|---|---|
| `completed` | Yes | Replay the stored status code and body |
| `completed` | No | `422`: key reused with a different request |
| `in_progress`, lease valid | Either | `409`: retry later |
| `in_progress`, lease expired | Yes | The previous worker died: take over and **resume**, don't restart |

### Gotchas
- **What gets stored.** Store the response once the operation has really started. If the request failed validation before doing anything (a malformed body), many APIs (Stripe among them) don't store a result, so the client can fix the request and reuse the key.
- **Crashed workers.** A worker that dies leaves `in_progress` forever unless there's a lease (`locked_until`). The worker that takes over must know how far the first one got. Record progress as **recovery points** ("payment row created", "PSP called") in the same transactions that do the work.
- **Replaying declines.** A stored `402 card declined` is replayed too. A client that wants to try again (new card, more funds) must send a new key.
- **Retention.** Keep keys at least as long as clients retry. 24 hours is common; Stripe documents that keys can be removed after they're at least 24 hours old.
- **Standardisation.** The IETF has an Internet-Draft for the `Idempotency-Key` header that describes the same `409`/`422` behaviour. It was still a draft at the time of writing.

**Drill:** for worksheet deep dive 6a, decide the response for each case, and say whether a row is stored: (1) first request, body fails JSON schema validation; (2) first request, card declined by the PSP; (3) retry of (2) with the same key and body; (4) retry 2 s after the first request while the PSP call (p99 3 s) is still running; (5) retry 2 minutes later after the first worker crashed right after calling the PSP. Then size the table: at 10M payments/day and ~1 KB per row, how big is it with 24 h retention, and with 7 days?
*Check:* (1) `400`, nothing stored (or stored and documented; either way, be consistent). (2) `402`, stored as `completed`. (3) Replay `402`. (4) `409`. (5) Lease expired: take over, see the recovery point "PSP called", and **query the PSP for the outcome** (or retry with the same PSP idempotency key), never charge blindly. Size: ~**10 GB** for 24 h, ~**70 GB** for 7 days.

---

## 2. Payments as state machines

### Enforce transitions in the database
Write the allowed transitions down as data (a table or a constant map in code) and apply each transition as a compare-and-set:

```sql
UPDATE payments
SET    status = 'SUCCEEDED', psp_reference = $2, version = version + 1, updated_at = now()
WHERE  id = $1
AND    status IN ('PENDING', 'UNKNOWN');
-- 0 rows updated: another worker (a webhook, the resolver) already moved it.
-- Re-read and decide; never overwrite blindly.
```

Record every transition in an append-only `payment_events` table in the same transaction, with the reason and the source (API, webhook, resolver, operator).

### States you'll meet in real card flows
| State | Why it exists |
|---|---|
| `REQUIRES_ACTION` | The bank asks for customer authentication (3-D Secure; required for many EU payments under PSD2's strong customer authentication). The payment waits for the customer, possibly for minutes |
| `AUTHORIZED` | The card is approved and funds are held, but not yet taken. Marketplaces often authorize at checkout and capture at shipping |
| `CAPTURED` / `SUCCEEDED` | Funds will move. Authorizations expire if not captured (typically after about a week, varying by card network and merchant type) |
| `UNKNOWN` | Timeout or connection reset: outcome not known yet |
| `REFUNDED` / `PARTIALLY_REFUNDED` | Money returned on our initiative |
| `DISPUTED` | The cardholder disputed the charge with their bank (a chargeback), possibly weeks or months later |

### Resolving UNKNOWN
Two sources, use both:
- **Webhooks** from the PSP: fast, but can be late, duplicated or out of order.
- **A resolver** that queries the PSP's status API by your reference, with backoff (e.g. after 10 s, 30 s, 2 min, 10 min...), and escalates to a human after a deadline.

A `PENDING` payment that never got a response is also a candidate for the resolver: your process may have died after sending the request.

**Drill:** size the resolver. Normally **0.1%** of payments time out (worksheet section 2). During a PSP incident at Black Friday peak (~1,160 payments/s), **5%** time out for **10 minutes**. The PSP's status API allows you **25 requests/s** (given). (a) How many payments enter `UNKNOWN` during the incident? (b) A naive resolver polls every unknown payment once a minute. At the end of the incident, how many status queries per second does it want, and what happens? (c) Describe a better resolver policy.
*Check:* (a) 1,160 × 0.05 × 600 s ≈ **34,800 payments**. (b) 34,800 / 60 s ≈ **580 queries/s**, 23× the limit, so the resolver itself gets rate limited (and adds load to a PSP that is already struggling). (c) Exponential backoff per payment, a global rate cap below 25/s, oldest-first or highest-value-first ordering, and rely on webhooks to resolve most of them. Your answer should keep these payments `UNKNOWN` (not `FAILED`) until resolved.

---

## 3. The double-entry ledger

### Accounts and normal balances
Each account has a type, and the type decides which side increases it:

| Type | Increases with | Example in the marketplace |
|---|---|---|
| Asset | Debit | Bank cash, PSP receivable |
| Expense | Debit | PSP fee expense |
| Liability | Credit | Merchant payable (what we owe sellers) |
| Revenue | Credit | Platform fee revenue |
| Equity | Credit | Owner's capital |

If every transaction balances, then **assets = liabilities + equity + revenue − expenses** always holds. That identity is a free consistency check.

### Queries you'll write
```sql
-- Any unbalanced transaction is a bug. This should always return zero rows.
SELECT transaction_id
FROM   ledger_entries
GROUP  BY transaction_id
HAVING SUM(CASE WHEN direction = 'D' THEN amount ELSE -amount END) <> 0;

-- Balance per account, as debits minus credits (flip the sign for credit-normal accounts).
SELECT account_id,
       SUM(CASE WHEN direction = 'D' THEN amount ELSE -amount END) AS debits_minus_credits
FROM   ledger_entries
GROUP  BY account_id;
```

Run the first query continuously (or enforce it at write time in the one function that writes transactions) and alert on any result.

### Design rules
- **One write path.** Only a ledger service writes entries, through one function that takes a whole transaction and checks the balance before committing.
- **Append-only, enforced.** Revoke `UPDATE` and `DELETE` on entry tables from the application role. Corrections are reversing transactions that reference the original.
- **Integer minor units, one currency per entry.** Rounding happens in exactly one place with a documented rule. When a 3% fee on €0.99 gives 2.97 cents, decide who gets the fraction, and make the entries sum exactly.
- **Balances are derived.** Keep periodic snapshots (balance as of a point) plus entries since then, rather than a mutable balance column updated on every write. That also avoids the hot-row problem from the lesson.
- **Two timestamps.** When the entry was recorded and when the money effectively moved (the effective date). Reports for finance usually need the second.

**Drill:** continue worksheet deep dive 6b after step 3. (4) The weekly payout sends the seller their whole payable balance to their bank account. (5) The PSP deducts the €40.00 refund from our next settlement (record it as a transaction between PSP receivable and bank cash). Write both transactions in cents, then compute the final balance of every account touched in steps 1–5 and verify the accounting identity.
*Check:* (4) Debit merchant payable 5,820 / credit bank cash 5,820. (5) Debit PSP receivable 4,000 / credit bank cash 4,000. Final balances: bank cash **10** (9,830 − 5,820 − 4,000), PSP receivable **0**, merchant payable **0**, fee revenue **180**, PSP fee expense **170**. Identity: assets 10 = liabilities 0 + revenue 180 − expenses 170. The platform's net from this order is **€0.10**, matching the lesson.

---

## 4. Exactly-once from at-least-once

### The pattern at every hop
Each hop is at-least-once delivery plus a deduplication key checked **in the same transaction** as the effect:

```sql
BEGIN;
-- Webhook dedupe: the insert fails to return a row if we've seen this event.
INSERT INTO psp_webhook_events (psp_event_id, payload)
VALUES ($1, $2)
ON CONFLICT (psp_event_id) DO NOTHING
RETURNING psp_event_id;
-- No row returned: already processed. ROLLBACK and answer 200 to the PSP.

UPDATE payments SET status = 'SUCCEEDED' ... WHERE id = $3 AND status IN ('PENDING', 'UNKNOWN');
INSERT INTO ledger_transactions ...;     -- UNIQUE(payment_id, type) blocks double booking
INSERT INTO outbox (topic, payload) ...;  -- published later by a relay
COMMIT;
```

If the dedupe record and the effect were in different transactions, a crash between them would either lose the effect or apply it twice.

### Webhook handling rules
- **Verify the signature** before trusting anything in a webhook. Webhooks arrive at a public URL.
- **Acknowledge fast** (return `2xx` within the PSP's timeout) and do heavy work asynchronously; otherwise the PSP retries and you get more duplicates.
- **Don't trust order.** A `payment.succeeded` may arrive after a `charge.refunded`. The state machine ignores transitions that are invalid from the current state, or fetches the current state from the PSP.
- **Treat webhook content as a hint.** For money decisions, many teams re-fetch the object from the PSP's API rather than trusting the payload.

### Where duplicates come from, quantified
Without guards, duplicates aren't rare edge cases. Retries happen exactly when things are slow, which is also when it's busiest.

**Drill:** quantify worksheet deep dive 6c. Of the **10,000** daily PSP timeouts (0.1% of 10M), assume **half** actually succeeded at the PSP. (a) If the system marked timeouts as `FAILED` and the order service retried with a *new* payment (and so a new PSP idempotency key), how many customers would be double-charged per day? (b) Which single guard prevents (a)? (c) The webhook endpoint takes 12 s to respond under load and the PSP's timeout is 10 s. What happens, and which two fixes apply?
*Check:* (a) **~5,000 double charges per day**. (b) Recording `UNKNOWN` and resolving it before any new attempt (with the PSP idempotency key reused for retries of the *same* payment). (c) The PSP considers delivery failed and redelivers, so every event is processed at least twice; fix by acknowledging fast and moving work to a queue, and by deduplicating on the event ID (which you need anyway).

---

## 5. Reconciliation

### What gets matched
| Source | What it says | Arrives |
|---|---|---|
| Our ledger | What we believe happened | Continuously |
| PSP transaction/settlement report | What the PSP processed and paid out, with fees | Daily (some PSPs also offer APIs) |
| Bank statement | What actually reached our account | Daily |

Matching runs ledger ↔ PSP by PSP reference and amount, then PSP payouts ↔ bank deposits by payout ID and amount.

### Kinds of breaks
| Break | Likely cause | Action |
|---|---|---|
| Timing | Settled after the cut-off | Carry forward; alert only if still open after N days |
| Missing in our ledger | Lost webhook, resolver bug | Fix payment and ledger; high priority |
| Missing at the PSP | We booked a charge that didn't happen | Stop fulfilment; investigate |
| Amount mismatch | Fees, FX rate, partial capture, rounding | Auto-explain known patterns; queue the rest |
| Duplicate | Double booking or double charge | Refund or reverse; root-cause |

### Operating it
- Track **match rate** and **unexplained amount** as metrics, with alerts on both. A rising unexplained amount is often the first sign of a bug.
- Age every open break and escalate by age and size.
- Every fix is a ledger transaction with a reason and a link to the break, so auditors can follow it.
- Match on **references you control**: send your payment ID as metadata or reference to the PSP so it appears in their reports.

**Drill:** size the human side of reconciliation for the worksheet's 10M payments/day. (a) If automatic matching resolves **99.9%** of lines, how many exceptions per day reach humans, and how many people does that take at **2 minutes** per exception and 8 working hours per person? (b) Repeat for **99.99%**. (c) Most exceptions turn out to be timing breaks. What change moves the match rate from (a) to (b) without hiding real errors?
*Check:* (a) **10,000/day** → 333 hours → about **42 people**. (b) **1,000/day** → ~33 hours → about **4 people**. (c) Classify timing breaks automatically (carry them forward and re-match the next day), and only alert on breaks older than the expected settlement delay. Your answer should keep unmatched *amounts* visible as a metric even when they're auto-classified.

---

## 6. Consistency and durability

### Synchronous replication in Postgres
```
# postgresql.conf on the primary
synchronous_standby_names = 'ANY 1 (standby_a, standby_b)'
synchronous_commit = on
```

With this, a commit returns only after at least one of the two standbys has flushed the WAL. A failover to that standby loses no committed payment (RPO = 0). Gotchas:
- With a **single** synchronous standby, the primary stops committing when that standby is down. `ANY 1` of two standbys avoids blocking on one failure.
- `synchronous_commit = remote_apply` additionally waits until the standby has applied the change, so reads on it see the commit. It's slower; use it only if you read money state from standbys.
- Failover must be automated *and* fenced, so the old primary can't keep accepting writes (split brain is a double-spend generator).

### What the extra round trip costs
A synchronous commit adds a network round trip to the standby: roughly 1 ms between availability zones in one region, and tens of ms or more between regions (approximate). For a payment that waits 400 ms for the PSP, a few extra ms don't matter. For a **hot row** they do: one row can be updated about 1 / (commit latency) times per second, because each update holds the row lock until its commit is acknowledged.

### Choosing what to give up
- Refuse (or answer `202 pending`) rather than guess when the database or PSP state is uncertain.
- Keep the **critical path small**: payment state, ledger, idempotency and outbox in one ACID database. Notifications, analytics and search are downstream and eventually consistent.
- Multi-region active-active for the ledger is rare and hard. Common choices: a single primary region with a synchronous standby in another zone and an asynchronous replica in another region (small RPO on regional disaster), or per-region ledgers when data residency requires it.

**Drill:** each payment needs about **3 commits** (create, mark pending, finalize). (a) With a synchronous standby in another zone (~1 ms round trip), how much latency does replication add per payment, and does it matter next to the PSP's 400 ms p50? (b) A naive design updates a running balance row for *platform fee revenue* on every payment. What is that row's approximate maximum update rate with 1 ms commits, and with a cross-region synchronous standby at ~70 ms? Compare both with the Black Friday peak of ~1,160 payments/s. (c) Which fix from the lesson removes the problem?
*Check:* (a) ~**3 ms**, under 1% of the PSP latency: irrelevant. (b) ~**1,000 updates/s** (just below the peak, so payments start queueing on that lock) and ~**14 updates/s** cross-region (unusable). (c) Derive the balance from entries plus snapshots instead of a running row, or split the account into N sub-accounts and sum on read.

---

## Further reading
- [Stripe API reference: idempotent requests](https://docs.stripe.com/api/idempotent_requests)
- [Stripe: Designing robust and predictable APIs with idempotency](https://stripe.com/blog/idempotency)
- [Brandur Leach: Implementing Stripe-like idempotency keys in Postgres](https://brandur.org/idempotency-keys)
- [IETF draft: The Idempotency-Key HTTP header field](https://datatracker.ietf.org/doc/draft-ietf-httpapi-idempotency-key-header/)
- [PostgreSQL: synchronous replication](https://www.postgresql.org/docs/current/warm-standby.html#SYNCHRONOUS-REPLICATION)
- [microservices.io: Transactional outbox](https://microservices.io/patterns/data/transactional-outbox.html)
- [Modern Treasury: Accounting for developers](https://www.moderntreasury.com/journal/accounting-for-developers-part-i)

Back to [the lesson](README.md).
