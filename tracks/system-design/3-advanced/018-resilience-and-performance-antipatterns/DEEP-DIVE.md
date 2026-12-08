# 018 · Deep dive: Resilience and performance antipatterns

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small design or estimation task that extends `exercise/worksheet.md`. Write your answer on paper or under a "Drills" heading in your copy of the worksheet, then check it against the criteria given with the drill (expected numbers are included where there is one right answer).

All availability, latency and throughput figures below are approximate, order-of-magnitude values. Measure your own system before relying on them.

Contents:
1. [Availability in numbers](#1-availability-in-numbers)
2. [Failover and leader election](#2-failover-and-leader-election)
3. [Protecting a service under load](#3-protecting-a-service-under-load)
4. [Health endpoints](#4-health-endpoints)
5. [The performance antipatterns](#5-the-performance-antipatterns)
6. [Diagnosing an incident](#6-diagnosing-an-incident)

---

## 1. Availability in numbers

### What you are measuring
"Availability" only means something once you define it. Two common definitions:

| Definition | Formula | Good for |
|---|---|---|
| Time-based | uptime / total time | Infrastructure, simple dashboards |
| Request-based | good requests / valid requests | User-facing services; matches SLOs (infra 009) |

A request-based number counts a 10-minute outage at 3 a.m. less than one at peak, which is usually what the business feels.

### Series, parallel and k-of-n
- **Series**: A = A₁ × A₂ × … × Aₙ. Every synchronous dependency in the request path multiplies in.
- **Parallel**: A = 1 − (1 − A₁)(1 − A₂)… Any one replica can serve.
- **k-of-n**: you need *k* of *n* instances to carry the load. With 6 instances at 99% each and 4 needed, the tier is up ~99.998% of the time (binomial sum). The point: **capacity is part of availability**. Five healthy servers that can't carry peak are an outage.

### Why the parallel number lies
The formula assumes independent failures and instant, perfect failover. Real failures are **correlated**:
- the same bad deploy or config push reaches both replicas;
- both sit in the same zone, on the same power or network;
- both depend on the same DNS, identity provider or certificate;
- the failover mechanism itself fails (or nobody has tested it in a year).

Treat parallel availability as a ceiling. A design review should ask "what do these replicas still share?"

### MTBF and MTTR
A = MTBF / (MTBF + MTTR). With one failure a month (MTBF ≈ 720 h):

| MTTR | Availability |
|---|---|
| 30 min | ~99.93% |
| 3 min | ~99.993% |

Detection time, paging, diagnosis and rollback are all MTTR. Faster detection and one-click rollback often buy a nine more cheaply than another replica.

**Drill:** (a) A request passes through 5 services, each 99.9%. What is the end-to-end availability, and how many hours of downtime per year? (b) Two independent replicas of a 99.5% component: what is the pair's availability? (c) A database fails once a month (MTBF ≈ 720 h). What is its availability with a 30-minute recovery, and with a 3-minute automated failover? (d) Name two things that make (b) optimistic.
*Check:* (a) 0.999⁵ ≈ **99.5%**, ~**44 h/year**. (b) 1 − 0.005² = **99.9975%**. (c) 720 / 720.5 ≈ **99.93%**; 720 / 720.05 ≈ **99.993%**. (d) Any two of: correlated failures (same deploy, zone, config), failover time, untested failover, shared dependencies.

---

## 2. Failover and leader election

### Active-passive vs active-active

| | Active-passive | Active-active |
|---|---|---|
| Traffic | Primary only; standby idle or read-only | All nodes/sites serve |
| Failover | Promote standby: seconds to minutes | Stop routing to the dead one: seconds |
| Data | One writer, simple consistency | Multiple writers need conflict handling, or a partitioned write path |
| Cost | Idle standby (hot = full cost, warm = partial, cold = cheap but slow) | No idle box, but each site needs **headroom** for the others' load |
| Typical use | Relational primary + standby | Stateless app tiers, multi-region read paths |

**RTO** (recovery time objective) is how long failover may take; **RPO** (recovery point objective) is how much recent data you may lose. Synchronous replication gives RPO ≈ 0 at the cost of write latency; asynchronous replication loses whatever was in flight (lesson 011 chose synchronous for money).

### The headroom trap
Two active sites at 70% each carry 140% of one site's capacity. Lose one and the survivor is overloaded, sheds or falls over, and a partial failure becomes total. Each of *n* sites should run below (n − 1) / n of its capacity, minus a safety margin for spikes.

### Leader election
Some work must happen exactly once at a time: a cron job, the single writer of a partition, the primary database. Common mechanisms: a consensus store (etcd, ZooKeeper, Consul), a Kubernetes `Lease` object, a database row with an expiry, or a Postgres advisory lock.

The hard part is not electing a leader; it's the **old leader that doesn't know it lost**. A process paused for 30 s (a long GC pause, a frozen VM) can wake up, still believe it holds the lease, and write. The fix is a **fencing token**: every new lease gets a higher number, and the resource rejects writes carrying a lower number than one it has already seen.

```
leader A gets lease, token 33 ── pauses ──────────────── wakes, writes with 33 → REJECTED (seen 34)
                         lease expires → leader B gets token 34 → writes with 34 → accepted
```

Prefer not needing a leader: idempotent jobs, work claimed row by row (`SELECT ... FOR UPDATE SKIP LOCKED`), or a managed scheduler that runs one instance.

**Drill:** the worksheet's Postgres gets an active-passive standby with asynchronous replication. (a) Replication lag is ~200 ms and checkout writes ~300 orders/s at peak: roughly how many orders could a failover lose? (b) Failover = 3 failed health checks 10 s apart, 30 s to promote, then clients reconnect via a DNS name with a 60 s TTL. Roughly what is the RTO? (c) With 4 failovers a year, what availability does failover time alone allow? (d) Would you switch to synchronous replication for orders? What does it cost?
*Check:* (a) ~**60 orders**. (b) 30 + 30 + 60 ≈ **2 min**. (c) 8 min / 525,600 ≈ **99.998%**. (d) Accept either answer if justified: synchronous replication costs a cross-zone round trip (~1 ms) per commit and stalls writes if the standby is unreachable (unless it falls back to async); for paid orders most teams accept that, as in lesson 011.

---

## 3. Protecting a service under load

### Overload is a positive feedback loop
Latency rises → requests queue → timeouts → clients retry → more load → latency rises further. The patterns below each cut one link of that loop.

### Bulkheads
Give each dependency (or tenant, or endpoint class) its own bounded pool. Size with Little's law: **in-flight = rate × latency**. If the payment provider normally takes 0.8 s and you see 50 checkouts/s per instance at peak, you need ~40 slots; cap it at, say, 60. When the provider slows to 8 s, the payment pool fills and rejects quickly, and the other 140 threads keep serving event pages.

### Retries, budgets and the retry storm
Retries at several layers multiply: (1 + r₁) × (1 + r₂) × … Three layers of 3 retries each is 64 attempts per original request. Retry at the layer closest to the failure that knows whether the call is idempotent, add full jitter, cap the total with a retry budget, and let a circuit breaker stop calls entirely. Backend 009 builds these.

### Queue-based load leveling
A queue absorbs a burst and lets consumers work at a steady rate. It only helps if (a) the burst is temporary and (b) the queue is **bounded**, with a maximum age after which work is dropped. A queue that grows for an hour is not leveling load; it's an outage with extra latency. A **virtual waiting room** for a ticket on-sale is load leveling for humans: admit users at the rate checkout can handle.

### Throttling, back-pressure and load shedding

| Technique | Who decides | Response |
|---|---|---|
| Throttling | The server, per client/tenant quota | `429` + `Retry-After` |
| Back-pressure | The consumer signals the producer | Bounded queues, `503`, gRPC flow control |
| Load shedding | The server, when it is near saturation | Cheap `503`, lowest-priority work first |

Shed **before** saturation and **at the front door**: rejecting at 1 ms is cheap; accepting and timing out after 30 s burns capacity twice. Rank traffic: checkout > browsing > recommendations > analytics beacons. Use the request's remaining deadline: if the client will give up in 200 ms and the work takes 500 ms, don't start it.

**Drill:** worksheet numbers. Peak checkout is ~300/s across 6 instances; the payment provider is degraded from 0.8 s to an average of 8 s. (a) How many requests are in flight to the payment provider, healthy and degraded? (b) Each instance has 200 threads shared by all endpoints. What happens to event-page requests? (c) Size a per-instance payment bulkhead of 60 slots. What is the maximum checkout throughput while degraded, and what happens to the rest? (d) Compute the worst-case calls to the payment provider per user tap with the worksheet's retry settings.
*Check:* (a) 300 × 0.8 = **240**; 300 × 8 = **2,400**. (b) 2,400 > 1,200 total threads: every thread blocks on payments and event pages queue and time out. (c) 360 slots / 8 s = **45 checkouts/s**; the rest get a fast "try again" (or a waiting-room position) instead of a hung request. (d) 4 × 3 × 4 = **48**.

---

## 4. Health endpoints

### Three kinds of check

| Check | Question | Fails when | Action |
|---|---|---|---|
| **Liveness** | Is the process stuck? | Deadlock, event loop blocked | Restart it |
| **Readiness** | Should I get traffic now? | Warming up, draining, local pool saturated | Stop routing; don't restart |
| **Deep / dependency** | Can I reach DB, cache, payments? | A dependency is down | Alert, degrade, don't eject |

The classic mistake is a liveness or readiness check that calls a shared dependency. One database blip, every instance fails, the load balancer ejects them all (or the orchestrator restarts them all), and a partial outage becomes total. Lesson 004 covers this from the load balancer's side.

### Make checks cheap and honest
- Serve health checks from a separate small pool, so a saturated request pool doesn't make a healthy process look dead (or the reverse: check pool saturation explicitly for readiness).
- Fail **open** when everything is unhealthy: some load balancers (AWS ALB, for example) route to all targets when every target fails its checks, because "all bad" usually means the check is wrong. Know what yours does.
- Add **external synthetic probes** from outside your network that run a real user journey (load event page, add to basket). They catch DNS, TLS and CDN failures that internal checks can't see.
- Report dependency status on a separate endpoint for dashboards, not for routing.

**Drill:** the worksheet's `/healthz` runs `SELECT 1` on Postgres and pings the payment provider with a 5 s timeout; the load balancer checks every 10 s and ejects after 2 failures. (a) Design replacement liveness and readiness checks. (b) How long does a truly dead instance keep receiving traffic with the new settings if you check every 5 s and eject after 3 failures? (c) What would you monitor instead of the payment ping?
*Check:* (a) Liveness: in-process only (the handler responds, the event loop/worker threads are not deadlocked). Readiness: warmed up, not draining, request pool below a saturation threshold; no shared-dependency calls. (b) ~**15 s** plus the LB's reaction time. (c) The payment client's own error rate and latency (RED metrics), circuit-breaker state, and an external synthetic checkout in test mode.

---

## 5. The performance antipatterns

### Symptom, evidence, fix
Each antipattern leaves a fingerprint in the metrics. Learn the fingerprint, not just the name.

| Antipattern | Evidence to look for | Fix | Trade-off of the fix |
|---|---|---|---|
| Busy database | High DB CPU with few queries; stored procedures building JSON/XML; `ORDER BY` on computed values | Move logic to the stateless tier; precompute | More data over the wire; logic in two places during migration |
| Busy frontend | API CPU near 100% even for cheap endpoints; PDF, image or crypto work in request threads | Background workers via a queue | Eventual completion; a job status to show the user |
| Chatty I/O | Query count per request grows with data size; trace shows 40 sequential spans | Batch (`IN (...)`), joins, coarser APIs | Bigger single responses; cache invalidation gets coarser |
| Extraneous fetching | Bytes returned ≫ bytes used; `SELECT *`; filtering or counting in application memory | Select columns, `COUNT` in the DB, paginate | More specific queries to maintain |
| Improper instantiation | Many `TIME_WAIT` sockets, TLS handshakes per request, "too many connections" | Share clients and pools for the process lifetime | Must make shared clients thread-safe and configure pool limits |
| Monolithic persistence | OLTP latency spikes when reports, logs or search run | Read replicas, a warehouse, a search engine, separate log storage | More systems to operate; replication lag |
| No caching | Identical queries repeated thousands of times per second | Cache-aside, CDN, request coalescing | Staleness the product must accept (lesson 002) |
| Noisy neighbor | One tenant's traffic correlates with everyone's latency | Per-tenant quotas, bulkheads, dedicated capacity for large tenants | Unused reserved capacity; harder pricing |
| Retry storm | Request rate rises as success rate falls; identical requests in logs | One retry layer, jitter, budgets, breakers | Some requests fail that a retry would have saved |
| Synchronous I/O | Threads blocked; pool exhausted while CPU is low | Async I/O, or move slow work to a queue | Harder code and error handling |

Note the busy database vs extraneous fetching tension: moving aggregation out of the database can make you fetch more rows. Push *filtering and counting* down to the database; pull *formatting and business logic* up to the app tier.

### N+1 in one picture
```
GET /events/42/seatmap
  SELECT * FROM events WHERE id = 42                         1 query
  SELECT * FROM sections WHERE event_id = 42                 1 query  → 40 sections
  SELECT * FROM seats WHERE section_id = ?   × 40            40 queries, ~20,000 rows total
                                                             = 42 round trips per page view
fixed:
  SELECT section_id, count(*) FILTER (WHERE status = 'available')
  FROM seats WHERE event_id = 42 GROUP BY section_id          1 query, 40 rows
```

**Drill:** the worksheet's event page. At peak, 8,400 event-page views/s each run the 42 queries above, and the seats query returns ~20,000 rows of ~100 bytes. (a) Queries per second and bytes per second from the database? (b) After the fix (2 queries, 40 small rows), with each of 6 instances caching the result for 2 s, how many queries per second hit the database for this event? (c) What does the 2 s cache cost the product, and who should agree to it?
*Check:* (a) ~**350,000 queries/s** and ~**17 GB/s**: impossible for one Postgres, which explains 100% CPU. (b) 6 instances × 2 queries / 2 s = **6 queries/s**. (c) Availability counts may be up to 2 s stale, so a buyer can pick a seat that just sold; checkout must re-check atomically, and the product owner should accept the "sorry, that seat just went" path.

---

## 6. Diagnosing an incident

### Mitigate, then diagnose, then fix
1. **Stabilise.** Shed load, open a waiting room, disable retries or non-essential features, stop batch jobs, roll back the last change. You don't need the root cause to stop the bleeding.
2. **Find the saturated resource.** USE for resources (utilisation, saturation, errors), RED for services (rate, errors, duration). The first thing to saturate is usually the cause; the rest are victims.
3. **Follow the multiplier.** Ask what turned one unit of user demand into many units of work: retries, N+1 queries, fan-out, cache misses.
4. **Fix in order of risk and reach.** Config changes (cache headers, retry counts, timeouts, pool sizes) before code; code before architecture.
5. **Add redundancy last.** Redundancy multiplies capacity; it doesn't fix a system that wastes 40× the work.

### Write it down
A blameless post-incident review records the timeline, what each metric showed, the antipatterns found, the fixes in priority order with owners, and what would have detected it sooner. The worksheet is one.

**Drill:** a new, smaller incident. At 09:00 a marketing email goes to 2M users. API p99 rises from 200 ms to 6 s; API CPU is 30%; DB CPU is 40%; the DB connection pool shows 100/100 in use with long waits; traces show each request opening a new connection to the recommendation service, which itself has p99 of 4 s. (a) What is the saturated resource? (b) Which two antipatterns are most likely? (c) What is the first mitigation, before any code change?
*Check:* (a) The connection pool (and the threads waiting on it), not CPU. (b) Synchronous I/O on a slow dependency, plus improper instantiation (new connection per request); a long-held DB connection during the remote call is also plausible. (c) Disable or time-box recommendations (feature flag, short timeout with an empty fallback) so requests release threads and connections; then fix client reuse and stop holding DB connections across remote calls.

---

## Further reading
- [Azure Architecture Center: Performance antipatterns](https://learn.microsoft.com/en-us/azure/architecture/antipatterns/)
- [Azure Architecture Center: Bulkhead pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/bulkhead), [Queue-Based Load Leveling](https://learn.microsoft.com/en-us/azure/architecture/patterns/queue-based-load-leveling), [Leader Election](https://learn.microsoft.com/en-us/azure/architecture/patterns/leader-election), [Health Endpoint Monitoring](https://learn.microsoft.com/en-us/azure/architecture/patterns/health-endpoint-monitoring)
- [AWS Builders' Library: Implementing health checks](https://aws.amazon.com/builders-library/implementing-health-checks/)
- [AWS Builders' Library: Leader election in distributed systems](https://aws.amazon.com/builders-library/leader-election-in-distributed-systems/)
- [Martin Kleppmann: How to do distributed locking](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html) (fencing tokens)
- [Google SRE book: Handling overload](https://sre.google/sre-book/handling-overload/)

Back to [the lesson](README.md).
