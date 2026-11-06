# Worksheet: design a marketplace payments system

Prompt: *"Design the payments system for an online marketplace. Buyers pay by card; the marketplace keeps a fee and pays out sellers weekly. Card processing is done by an external payment service provider (PSP)."*

Given by the "interviewer" when you ask:
- **10M payments/day**; on Black Friday the peak is **10× the average rate**
- The platform fee is **3%**
- PSP latency: p50 **400 ms**, p99 **3 s**; about **0.1%** of PSP calls time out with an unknown outcome
- Each payment creates **3 ledger entries**; the later settlement and payout add **5 more** (~8 per payment). Each entry ~**200 bytes**
- Financial records must be kept **7 years**

## 1. Requirements (5 min)
Functional:

Out of scope:

Non-functional (correctness, consistency, availability, latency, auditability). Which one wins when they conflict?

## 2. Estimates (5 min)
Payments per second (average, Black Friday peak):

Ledger rows per day, storage per year and for 7 years:

Payments per day that end up in an unknown state:

Does any of this require sharding? What *is* the scaling concern?

## 3. API (3 min)
Create a payment, read it, refund it. Include headers and the status codes you return for success, card declined, pending/unknown.

## 4. Data model (5 min)
Tables for payments, idempotency keys and the ledger. What constraints protect correctness?

## 5. High-level architecture (5 min)
Include the PSP, webhooks, the ledger, the unknown-state resolver and reconciliation.

```



```

## 6. Deep dives (10 min)
**a) The idempotent request flow.** Step by step, what happens on the first `POST /v1/payments` and on a retry with the same key, including when the PSP times out?

**b) Ledger entries.** Write the entries (amounts in cents) for:
1. A €100.00 payment with the 3% fee
2. The PSP settles the money into our bank account two days later, minus its own **€1.70** processing fee
3. The buyer gets a **€40.00** partial refund, and the platform returns the proportional share of its fee

After step 3, what does the seller's payable balance show, and what is the platform's fee revenue?

**c) Where "exactly-once" can break.** List every hop where a duplicate or a lost update can happen, and the guard for each.

**d) Reconciliation.** What do you compare, how often, and what happens with each kind of mismatch?

## 7. Bottlenecks and trade-offs (3 min)
Hint: look at which ledger account is touched by *every* payment.

## 8. What changes at 10× (2 min)
100M payments/day, multiple countries, and a second PSP:
