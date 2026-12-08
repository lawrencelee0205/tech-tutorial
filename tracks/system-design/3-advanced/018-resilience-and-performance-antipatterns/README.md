# 018 · Resilience and performance antipatterns

> Track: `system-design` · Level: advanced · Time: ~35–40 min

## Why it matters (2 min)
Most outages are not exotic. They are the same dozen mistakes: a retry loop that multiplies load, a health check that ejects every server at once, a page that runs 40 queries when it needs one, a report that shares the database with checkout. Knowing the patterns by name lets you read an incident's metrics and say "that's a retry storm on top of a busy database" in minutes. Deciding which fix goes first, how many nines are worth paying for, and what to shed when you can't serve everyone are judgments about your users and your budget.

## Core concepts (8–10 min)

**Availability in numbers.** Each nine costs more than the last.

| Availability | Downtime / year | Downtime / 30 days |
|---|---|---|
| 99% | ~3.7 days | ~7.2 h |
| 99.9% | ~8.8 h | ~43 min |
| 99.95% | ~4.4 h | ~22 min |
| 99.99% | ~53 min | ~4.3 min |

- **In series** (a request needs *all* of them): A = A₁ × A₂ × … Five 99.9% dependencies ≈ 99.5%.
- **In parallel** (*any one* will do): A = 1 − (1 − A₁)(1 − A₂)… Two 99.5% replicas ≈ 99.9975%.
- The parallel formula assumes **independent failures and instant failover**. Shared config, deploys, regions and slow failover break both, so treat it as an upper bound. And A = MTBF / (MTBF + MTTR): halving recovery time is often cheaper than adding a replica.

```
 series:   LB ── API ── DB ── payments                  A = product: weaker than the weakest link
 parallel: LB ── API ──┬─ DB primary ─┬── payments      DB term = 1 − (1 − A_primary)(1 − A_standby)
                       └─ DB standby ─┘
```

**Fail-over.** *Active-passive*: a standby takes over when the primary fails (hot, warm or cold); simple and consistent, but you pay for idle capacity and failover takes seconds to minutes (RTO) and may lose recent writes (RPO). *Active-active*: every node serves traffic; no idle capacity and near-instant failover, but writes need conflict handling (lesson 006) and each site must have **headroom to absorb the other's load**. Either way, something must decide who is primary: **leader election** with leases and fencing tokens, never "whoever thinks they are".

**Reliability patterns:**

| Pattern | Idea | Watch out |
|---|---|---|
| **Bulkhead** | Separate pools per dependency or tenant, so one can't exhaust all threads/connections | Pools sized too small waste capacity |
| **Circuit breaker**, **retry** | Fail fast on a dead dependency; retry transient errors with backoff + jitter ([backend 009](../../../backend/3-advanced/009-retries-timeouts-circuit-breakers/)) | Retry at **one** layer only |
| **Queue-based load leveling** | Put a queue between a spiky producer and a steady consumer ([005](../../2-intermediate/005-queues-and-async-processing/)) | Unbounded queues just hide overload |
| **Throttling** | Cap use per tenant/client ([007](../../2-intermediate/007-rate-limiting/)) | Pick the key and the scarce resource |
| **Back-pressure / load shedding** | Signal "slow down" upstream; reject cheaply (`503`) before you're saturated, lowest priority first | Shed early; accepted-then-timed-out work is wasted twice |
| **Leader election** | One instance runs the singleton job or owns the write path | Split brain without fencing |
| **Health endpoint monitoring** | Liveness, readiness, external probes ([004](../../1-beginner/004-load-balancing/)) | Deep checks on shared dependencies eject everyone |

**Performance antipatterns** (names from the Azure Architecture Center catalogue):

| Antipattern | Typical symptom | Usual fix |
|---|---|---|
| **Busy database** | DB CPU high from logic, formatting, aggregation in SQL | Move work to the app tier or precompute |
| **Busy frontend** | Web/API CPU pegged by heavy work in request threads | Offload to background workers |
| **Chatty I/O** | Many small calls per request (N+1) | Batch, join, coarser APIs |
| **Extraneous fetching** | `SELECT *`, huge payloads, filtering in memory | Fetch only the columns/rows needed; paginate |
| **Improper instantiation** | New client/connection per request; handshake and port exhaustion | Create once, reuse (pools, singletons) |
| **Monolithic persistence** | One DB for OLTP, reports, logs, sessions, search | Fit-for-purpose stores, replicas ([013](../../2-intermediate/013-choosing-a-data-store/)) |
| **No caching** | Identical reads hit the DB every time | Cache-aside, CDN ([002](../../1-beginner/002-caching-strategies/)) |
| **Noisy neighbor** | One tenant's spike degrades everyone | Per-tenant quotas, bulkheads, isolation |
| **Retry storm** | Load multiplies as errors rise | Backoff, jitter, budgets, one retry layer |
| **Synchronous I/O** | Threads blocked on slow I/O; pool exhaustion | Async I/O, move to a queue |

**Diagnose in order:** stop the bleeding first (shed, cap retries, turn off the report), then fix the cause, then add the redundancy. Read the metrics ([infra 009](../../../infra/3-advanced/009-observability-metrics-logs-traces/)) before you guess.

## Hands-on (25–30 min)
Work through `exercise/worksheet.md`, an incident review for a ticketing platform's big on-sale, then compare with `solution/worksheet.md`.

## Check yourself
1. Checkout needs an API tier (99.95%), a database (99.9%) and a payment provider (99.95%). What's the best checkout availability you can claim? What does a database standby change?
2. Mobile clients retry 3 times, the gateway 2 times, and the API 3 times to the payment provider. How many payment calls can one user tap cause in the worst case?
3. Why can an active-active pair running at 70% utilisation each be *less* available than one server?

<details>
<summary>Answers</summary>

1. 0.9995 × 0.999 × 0.9995 ≈ **99.8%** (~17 h/year). A standby raises the DB term towards 99.99%+ if failover is fast and automatic, giving ≈ 99.89%; the API tier and payment provider now dominate. You can't claim more than your weakest series dependency allows.
2. (1 + 3) × (1 + 2) × (1 + 3) = **48**. Retry at one layer, add jitter and a retry budget, and make the payment call idempotent.
3. When one side fails, the survivor gets 140% of its capacity and falls over too, turning a partial failure into a total one. Each side needs headroom to carry the full load (below ~50% each, minus a safety margin).

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (availability in numbers, failover and leader election, protecting a service under load, health endpoints, the performance antipatterns, diagnosing an incident), each with a drill
- [Azure Architecture Center: Performance antipatterns for cloud applications](https://learn.microsoft.com/en-us/azure/architecture/antipatterns/)
- [AWS Builders' Library: Using load shedding to avoid overload](https://aws.amazon.com/builders-library/using-load-shedding-to-avoid-overload/)
- [Google SRE book: Addressing cascading failures](https://sre.google/sre-book/addressing-cascading-failures/)

## Next
→ That's the end of the system design track. Revisit the [track overview](../../README.md), then redo the 009–012 worksheets from a blank page in a month. This time, name the patterns from 013–018 that each design uses (which data store and why, where events or a queue sit, what the failure modes are and which antipatterns you avoided). If you can justify each choice against the requirements, not just name it, it's working.
