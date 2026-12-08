# Worksheet: the on-sale incident at a ticketing platform

You are on the review for last Friday's incident. A ticketing platform sells seats for ~340 venues. At **19:00** a stadium tour went on sale. Within two minutes the whole platform was down for every venue, and it stayed degraded for 50 minutes.

**The system:**
```
 mobile app / web ─▶ CDN ─▶ API gateway ─▶ load balancer ─▶ 6 × API instances (one zone)
                                                                │  200 threads each, shared by all endpoints
                     ┌──────────────────────┬───────────────────┼──────────────────────┐
                     ▼                      ▼                   ▼                      ▼
             Postgres (single primary)  payment provider   SMTP email provider   PDF/QR ticket rendering
             orders, seat holds,        (sync call,         (sync, in checkout)    (in the API process,
             sessions, audit log,        30 s timeout)                              in checkout)
             search (LIKE '%..%'),
             finance reports
```

**Config, from the repos:**
- Mobile app: on any error, retry **3 times** after a fixed **1 s** delay. API gateway: retry **2 times** on 5xx or timeout. API → payment provider: retry **3 times**, no backoff.
- `GET /events/{id}` (the event page and seat map) sends `Cache-Control: no-store`. Per view it runs: 1 query for the event, 1 for its 40 sections, then 1 query **per section** for seats (`SELECT *`, ~20,000 rows of ~100 bytes in total), and counts available seats in application code.
- The payment and email clients are constructed **inside the request handler** (a new HTTP client, and so a new TLS connection, per call).
- `/healthz` runs `SELECT 1` on Postgres and pings the payment provider, 5 s timeout. The load balancer checks every 10 s and ejects an instance after 2 failures.
- A `release-expired-holds` cron runs **on every API instance** every minute: `UPDATE seats SET status = 'available' WHERE hold_expires_at < now()`.
- Finance's daily sales report is scheduled for **19:00** on the primary.

**Metrics:**

| Time | Edge req/s | API p99 | API CPU | DB CPU | DB connections | Payment p99 | Notes |
|---|---|---|---|---|---|---|---|
| 18:55 | 800 | 300 ms | 25% | 35% | 120 / 500 | 1 s | Normal Friday |
| 19:00 | 12,000 | 4 s | 70% | 92% | 480 / 500 | 2 s | On-sale opens; finance report starts |
| 19:02 | 31,000 | 30 s (timeouts) | 95% | 100% | 500 / 500 | 12 s | Lock waits and deadlocks on `seats` in DB logs |
| 19:03 | 34,000 | n/a | n/a | 100% | 500 / 500 | 12 s | LB marks 6/6 instances unhealthy; small venues' box offices fail |
| 19:05 | 28,000 | flapping | 95% | 100% | 500 / 500 | 10 s | API logs: `cannot assign requested address`; instances flap in and out |

Around 70% of edge requests are event-page views; peak checkout attempts are about **300/s**. Healthy payment latency averages **0.8 s**; during the incident it averaged **~8 s**.

## 1. Read the evidence (5 min)
Which resource saturated first? Which symptoms are causes and which are victims?

Why did edge traffic keep rising from 12,000 to 34,000 req/s after 19:00?

## 2. Estimates (5 min)
Worst-case payment calls caused by one user tap on "Pay":

Event page at peak (70% of 12,000 req/s): database queries per second, and bytes per second read from Postgres:

In-flight payment calls at 300 checkouts/s, healthy and during the incident. Compare with the total thread count:

## 3. Name the antipatterns (8 min)
For each, the evidence from the incident. Leave a row blank if you think it isn't present.

| Antipattern | Evidence |
|---|---|
| Busy database | |
| Busy frontend | |
| Chatty I/O | |
| Extraneous fetching | |
| Improper instantiation | |
| Monolithic persistence | |
| No caching | |
| Noisy neighbor | |
| Retry storm | |
| Synchronous I/O | |

Which missing reliability patterns made it worse (bulkhead, circuit breaker, load leveling, throttling, load shedding, leader election, health endpoints)?

## 4. Fixes in priority order (7 min)
**Tonight** (config or flags only, the next on-sale is Monday):

**This week:**

**This quarter:**

For your top three fixes, what does each one cost or risk, and who has to agree?

## 5. Availability math (5 min)
Monthly availability of each component in the checkout path: CDN + gateway + LB together **99.99%**, API tier in one zone **99.9%**, Postgres single primary **99.9%**, payment provider **99.95%**, SMTP provider **99.9%**.

Checkout availability today, and hours of downtime per year:

Proposed: API tier across two zones (each zone 99.9%, independent), Postgres primary + standby with automatic failover, email moved out of the checkout path. Checkout availability now (show the naive number, then a realistic one):

What now limits checkout availability, and what could you do about it?

## 6. Failover and the singleton job (3 min)
Active-passive or active-active, for the API tier and for Postgres? Why?

What goes wrong with `release-expired-holds` running on 6 instances, and how do you fix it?

Redesign `/healthz`:
