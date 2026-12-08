# Worksheet: the on-sale incident at a ticketing platform (solution)

One reasonable review. The things to check in your own answer: did you separate causes from victims, find the *multipliers* (retries, N+1, no cache), put cheap mitigations before rebuilds, and treat the availability numbers as upper bounds?

## 1. Read the evidence
- **First to saturate: Postgres.** DB CPU was already 92% at 19:00, before API CPU or connections maxed out. The finance report started at the same moment as a 15× traffic spike, and every event-page view ran 42 queries with no caching.
- **Victims:** API threads (blocked waiting for DB connections and the payment provider), API p99, the health checks, the small venues.
- **The payment provider is partly a victim too:** its p99 rose to 12 s while we sent it up to 48 calls per tap over new TLS connections. It may also have been genuinely slow; you can't tell from these metrics alone, and you'd ask the provider. Either answer is acceptable if you say what evidence would decide it.
- **Why traffic rose to 34,000 req/s:** retries. Every timeout became up to 4 app attempts × 3 gateway attempts = 12 requests at the API, all on a fixed 1 s delay (synchronized waves), plus users refreshing a page that wasn't loading. Fewer than 3,000 real user actions per second can look like 34,000 req/s. Then the LB ejected all six instances, so *every* request failed and was retried.

## 2. Estimates
- **Retry amplification:** (1 + 3) × (1 + 2) × (1 + 3) = **48 payment calls** per tap, worst case. Without idempotency keys on the payment call, some of those may be real double charges: check that next (lesson 011).
- **Event page:** 0.7 × 12,000 = 8,400 views/s × 42 queries ≈ **350,000 queries/s**; 8,400 × ~2 MB ≈ **17 GB/s** read from Postgres. Either number alone is far beyond one Postgres primary. This is the main cause.
- **Payment in flight (Little's law):** 300/s × 0.8 s = **240** healthy; 300/s × 8 s = **2,400** during the incident. The fleet has 6 × 200 = **1,200 threads** shared by all endpoints, so payments alone could occupy every thread. Synchronous email (a second or two) and PDF rendering hold checkout threads even longer.

## 3. Name the antipatterns

| Antipattern | Evidence |
|---|---|
| Busy database | DB CPU at 100% from work that doesn't belong there: finance aggregations and `LIKE '%..%'` search (full scans) on the OLTP primary. Strictly, the catalogue's "busy database" is about application logic running in the DB; you can argue this one either way, as long as you name the work that should move. |
| Busy frontend | PDF/QR rendering in the API process during checkout, competing for CPU with every other endpoint (API CPU 95%). |
| Chatty I/O | One seat query per section: 42 round trips per event-page view (N+1). |
| Extraneous fetching | `SELECT *` on ~20,000 seat rows just to count available seats in application code. |
| Improper instantiation | New payment and email HTTP clients per request: a TLS handshake per call and `cannot assign requested address` (ephemeral ports used up by `TIME_WAIT` sockets). |
| Monolithic persistence | Orders, seat holds, sessions, audit log, search and finance reports all on one primary. The 19:00 report collided with the on-sale. |
| No caching | `Cache-Control: no-store` on an event page that is identical for every viewer except for availability counts. |
| Noisy neighbor | One stadium on-sale took down box offices for ~340 other venues: no per-venue limits or isolation. |
| Retry storm | Three retry layers, fixed delays, no jitter or budget: 12,000 → 34,000 req/s. |
| Synchronous I/O | Payment (30 s timeout) and SMTP called inline in request threads. |

All ten are present. That's deliberate, but realistic: these antipatterns arrive together, because they all come from "it was fine at 800 req/s".

**Missing reliability patterns:** no bulkhead (payment calls could take every thread); no circuit breaker on the payment provider; no load leveling (a waiting room for the on-sale); no throttling per venue; no load shedding (the API accepted work it then timed out on); no leader election for the cron; health checks that tested shared dependencies and ejected the whole fleet.

## 4. Fixes in priority order
**Tonight** (config, flags, scheduling):
1. **Stop the retry multiplier.** Gateway retries to 0 for `POST`, app retries to 1 with jittered backoff (needs an app release, so also server-side: return `Retry-After` and shed with `503`). API → payment: 1 retry with jitter, only with an idempotency key.
2. **Fix `/healthz`** so it doesn't call Postgres or the payment provider (section 6). This alone would have kept a partial outage partial.
3. **Move the finance report** off 19:00 and onto a read replica (or a snapshot), and disable `LIKE` search during on-sales.
4. **Cache the event page:** short TTL (1–5 s) at the CDN for the event and seat map, with request coalescing at the origin. Availability counts become seconds stale; checkout re-checks the seat atomically.
5. **Run the cron on one instance only** (a flag or the scheduler), until section 6's fix lands.
6. **Open a virtual waiting room** for Monday's on-sale: admit buyers at the rate checkout can handle (~a few hundred per second), and show everyone else their position.

**This week:**
- Replace the N+1 and `SELECT *` with one `GROUP BY` count query (DEEP-DIVE section 5).
- Create the payment and email clients once per process, with bounded connection pools.
- **Bulkheads:** a bounded pool for payment calls (e.g. 60 per instance), a circuit breaker on the provider, a 5–10 s timeout instead of 30 s.
- Move email and PDF rendering to a queue with workers; the checkout response says "your tickets are on their way".
- Per-venue quotas on checkout and holds, so a stadium can't starve the small venues.

**This quarter:**
- Split persistence: read replica for reports, a search engine for search, audit logs and sessions out of the primary.
- Postgres standby with automatic failover; API tier across two zones.
- Load tests at 2× the expected on-sale peak, and an on-sale runbook (who opens the waiting room, which features get turned off).

**Costs and who agrees** (accept any three, justified):
- Caching the seat map: buyers sometimes pick a seat that just sold. Product owner signs off on the "that seat just went" message.
- Waiting room: buyers wait in a queue instead of hammering refresh; fairness rules (random vs first come) are a business and PR decision.
- Async email/PDF: tickets arrive seconds later; support and product must accept it.
- Fewer retries: a few requests that a retry would have saved now fail fast. Mobile team ships the change.
- Per-venue quotas: big venues may hit limits; sales/account management negotiates them.

## 5. Availability math
**Today** (all in series): 0.9999 × 0.999 × 0.999 × 0.9995 × 0.999 ≈ **99.64%**, about **31 h of downtime a year** (~2.6 h a month).

**Proposed:**
- API tier, two independent zones: 1 − 0.001² = 99.9999%. Postgres primary + standby: 1 − 0.001² = 99.9999%. Email removed from the path.
- Naive: 0.9999 × 0.999999 × 0.999999 × 0.9995 ≈ **99.94%** (~5 h/year).
- Realistic: zones share deploys and config, and failover takes minutes, so call each of those tiers ~99.99%. 0.9999 × 0.9999 × 0.9999 × 0.9995 ≈ **99.92%** (~7 h/year). Any value between your naive and realistic numbers is fine if you say which assumptions you relaxed.

**What limits it now:** the **payment provider** (99.95%, ~4.4 h/year), the one remaining single dependency. Options, each with a trade-off:
- **Degrade instead of fail:** hold the seat for 10–15 minutes and let the buyer complete payment when the provider recovers; the business decides whether a hold is worth the risk of unsold seats.
- **A second provider** for availability: never retry on provider B while a payment is unknown at provider A (lesson 011). More integration, reconciliation and contract work.
- **Measure the real number.** A contractual SLA is not the provider's actual availability, and both differ from what your users see.

Also note: none of this redundancy would have saved Friday. Friday was overload and multiplication, not a component failing. Fix section 4 first.

## 6. Failover and the singleton job
**API tier: active-active** across two zones. It's stateless, so any instance can serve. The catch is headroom: each zone must carry peak on its own, so run each below ~50% at peak (minus a margin), or autoscale fast enough and shed until it does.

**Postgres: active-passive** (primary + standby, automatic failover). Multi-writer Postgres adds conflict handling we don't need at 300 orders/s. Use **synchronous** replication for orders and holds (RPO ≈ 0, ~1 ms extra per commit), or accept a few seconds of lost orders with async. Either is acceptable if you name the RPO and who signed off on it.

**`release-expired-holds` on 6 instances:** six identical `UPDATE`s every minute contend for row locks on `seats` with checkout, causing the lock waits and deadlocks in the logs, and do 6× the work. Fixes, best first:
- **Don't need the job:** treat a seat as available when `status = 'held' AND hold_expires_at < now()`. Expiry becomes a read-time check; a slow sweeper can tidy up later.
- **One runner:** leader election with a lease (Postgres advisory lock, a Kubernetes `Lease`, or a scheduler that guarantees one run), plus small batches (`... LIMIT 1000` with `FOR UPDATE SKIP LOCKED`) so it never holds many locks at once. Make it idempotent so a double run is harmless.

**`/healthz` redesign:**
- **Liveness:** in-process only (the server answers; worker threads aren't deadlocked). Restart on failure.
- **Readiness:** warmed up, not draining, request pool below ~90% busy. No calls to Postgres or the payment provider. Stop routing on failure.
- **Dependencies:** report payment and DB health on a separate status endpoint and as metrics (error rate, latency, circuit-breaker state) for dashboards and alerts.
- **External synthetic checks:** a probe that loads an event page and runs a test-mode checkout from outside the network every minute.
- Check every 5 s, eject after 3 failures (~15 s), and know what the load balancer does when *all* targets fail.
