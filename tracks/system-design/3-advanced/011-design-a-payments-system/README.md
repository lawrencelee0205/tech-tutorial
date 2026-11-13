# 011 · Design a payments system

> Track: `system-design` · Level: advanced · Time: ~35–40 min

## Why it matters (2 min)
Payments flip the usual priorities: throughput is modest, but **correctness is everything**. Charging someone twice, losing a successful charge, or not being able to explain where €1.20 went are each worse than a few seconds of downtime. The hard parts are decisions about failure: what to do when a call to the payment provider times out, what counts as the source of truth, and who resolves mismatches. Those are judgment calls involving finance, legal and support, not just code.

## Core concepts (8–10 min)

**Idempotency keys.** The client sends `Idempotency-Key: <uuid>` with every mutating request. The server stores `(merchant, key) → request hash, status, response` *before* doing the work:
- New key → do the work, store the response
- Same key, finished → return the stored response (no second charge)
- Same key, still in progress → `409`, retry later
- Same key, different body → `422` (client bug)

And pass your own payment ID as the idempotency key **to the payment provider (PSP)**, so your retries can't double-charge either.

**Payments are state machines**, and every transition is recorded:
```
CREATED ──▶ PENDING (sent to PSP) ──▶ SUCCEEDED ──▶ (PARTIALLY_)REFUNDED
                     │          └───▶ FAILED
                     └── timeout ──▶ UNKNOWN ──(resolve via PSP status API / webhook)──▶ SUCCEEDED | FAILED
```
**UNKNOWN is a real state.** A timeout means "we don't know", not "failed". Telling the customer "failed" when the card was actually charged is how double payments happen.

**Double-entry ledger.** Every money movement is a transaction of entries where **debits = credits**. Entries are append-only; mistakes are fixed with new, reversing entries, never `UPDATE`. Balances are sums of entries. Example, a €100 payment with a 3% platform fee (amounts in cents):

| Account | Debit | Credit |
|---|---|---|
| PSP receivable (money the PSP owes us) | 10,000 | |
| Merchant payable (money we owe the seller) | | 9,700 |
| Platform fee revenue | | 300 |
| **Total** | **10,000** | **10,000** |

Store money as **integer minor units** plus a currency (never floats; and not every currency has 2 decimals: JPY has 0).

**Exactly-once is an illusion** built from at-least-once + idempotency at *every* hop: client → you (idempotency key), you → PSP (PSP idempotency key), PSP → you (webhooks arrive twice: dedupe by event ID), your state change → your ledger (one DB transaction, unique constraints). Miss one hop and duplicates leak through.

**Reconciliation.** Your ledger, the PSP's settlement report and the bank statement are three independent records of the same money. A daily job matches them line by line; every mismatch (missing on one side, different amount, unexpected fee) goes to a queue for a human. Reconciliation is how you *find out* that something in the chain above was wrong. Every serious payments system has it.

**Consistency choice:** money movement is **CP** (lesson 006): a relational ACID database, synchronous replication to a standby (no lost writes on failover), and refusing requests over guessing.

## Hands-on (25–30 min)
Work through `exercise/worksheet.md` using the 8-step structure from lesson 009, then compare with `solution/worksheet.md`.

## Check yourself
1. The call to the PSP times out after 10 s. What status do you record, and what do you tell the client?
2. Why is a ledger append-only, and how do you correct a wrong entry?
3. A client retries `POST /payments` with the same idempotency key but a different amount. What should happen?

<details>
<summary>Answers</summary>

1. `UNKNOWN` (not failed). Tell the client it's pending (`202` + payment ID, or an error that tells it to retry with the *same* key). A resolver queries the PSP using your idempotency key/reference, or waits for the webhook, and moves the payment to SUCCEEDED or FAILED.
2. Auditability: you must be able to reconstruct every balance at any point in time and prove how money moved. Corrections are new reversing entries (and new correct ones), so the history shows both the mistake and the fix.
3. Reject it (`422`): the key is bound to the original request's hash. Silently charging the new amount or returning the old response would both hide a client bug.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (idempotency keys, payment state machines, the double-entry ledger, exactly-once from at-least-once, reconciliation, consistency and durability), each with a drill
- [Stripe: Designing robust and predictable APIs with idempotency](https://stripe.com/blog/idempotency)
- [Modern Treasury: Accounting for developers](https://www.moderntreasury.com/journal/accounting-for-developers-part-i)

## Next
→ [012 · Designing systems with LLMs](../012-designing-systems-with-llms/)
