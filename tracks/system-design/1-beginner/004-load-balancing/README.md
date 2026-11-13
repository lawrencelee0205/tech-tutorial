# 004 · Load balancing

> Track: `system-design` · Level: beginner · Time: ~25 min

## Why it matters (2 min)
The moment you have more than one server, something has to decide which one handles each request, and notice when one is sick. Get it wrong and you get uneven load, outages caused by your own health checks, or users logged out on every deploy. Choosing the algorithm, the health-check semantics and how much capacity to keep in reserve depends on your traffic shape and failure budget, not on a config template.

## Core concepts (8–10 min)

```
                     ┌──────────────┐
 clients ──DNS──▶    │ load balancer│ (itself redundant: pair + floating IP, or managed/anycast)
                     └──┬────┬────┬─┘
                        ▼    ▼    ▼
                      app1 app2 app3      ← stateless; any one can serve any request
                        └────┼────┘
                             ▼
                     Redis / DB (shared state)
```

**L4 vs L7:**

| | L4 (transport) | L7 (application) |
|---|---|---|
| Sees | IP, port, TCP/UDP | HTTP method, path, headers, cookies |
| Can do | Forward connections; very fast, cheap, any protocol | Route `/api` vs `/static`, terminate TLS, retries, header-based canaries, per-request balancing |
| Examples | AWS NLB, IPVS, HAProxy in TCP mode | AWS ALB, NGINX, Envoy, HAProxy in HTTP mode |
| Gotcha | Balances *connections*, not requests: one long-lived HTTP/2 or gRPC connection pins all its requests to one backend | More CPU per request; it's another hop that must be HA |

**Algorithms:**
- **Round robin / weighted round robin:** simple; fine when requests are uniform and servers are equal (weights for unequal servers).
- **Least connections / least outstanding requests:** better when request cost varies a lot (5 ms vs 5 s).
- **Power of two choices:** pick two backends at random, send to the less loaded. Nearly as good as least-loaded, without global state.
- **Hash-based (IP hash, consistent hashing):** same key → same backend. Useful for caches; covered properly in 008.

**Health checks.** *Active*: the LB polls `/healthz` every *i* seconds and ejects a backend after *n* failures (detection time ≈ i × n). *Passive*: the LB watches real traffic for errors and timeouts. Separate **liveness** ("the process is alive; restart me if not") from **readiness** ("I can take traffic right now"). Don't make every instance's health depend on a shared dependency: if the DB blips and all instances report unhealthy, the LB has nowhere to send traffic, and a partial outage becomes total.

**Sticky sessions vs stateless services.** Sticky sessions (affinity cookie) pin a user to one server so in-memory session data keeps working. Costs: uneven load, lost sessions when that server dies or deploys, harder autoscaling. Prefer **stateless** app servers: keep sessions in Redis/DB or a signed token, so any instance can serve any request and instances become disposable.

**Capacity rule:** size for peak *with a failure domain gone* (N+1 instances, or one AZ down), not for peak with everything healthy.

## Hands-on (10–15 min)
Fill in `exercise/worksheet.md`, then compare with `solution/worksheet.md`.

## Check yourself
1. Your gRPC service sits behind an L4 load balancer. Three backends, but one runs at 90% CPU and two are idle. Why?
2. Health checks run every 10 s, with 3 failures required to eject. Roughly how long does a dead instance keep receiving traffic?
3. Why can a health check that queries the database make an outage worse?

<details>
<summary>Answers</summary>

1. gRPC uses long-lived HTTP/2 connections; an L4 balancer balances *connections*, so most requests ride the one connection that landed on that backend. Use an L7 (HTTP/2-aware) balancer or client-side balancing, or periodically recycle connections.
2. Up to ~30 s (10 s × 3), plus however long the LB takes to act. Passive checks and retries on another backend shrink the blast radius.
3. A DB hiccup makes *every* instance fail its check at once; the LB ejects them all and serves nothing, even for requests that didn't need the DB. Keep readiness about the instance itself; handle dependency failures in the request path (timeouts, degraded responses).

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (L4 vs L7, algorithms, health checks, sticky sessions vs stateless, capacity with a failure domain gone), each with a drill
- [Sam Rose: Load balancing (interactive visual essay)](https://samwho.dev/load-balancing/)
- [Google SRE book: Load balancing in the datacenter](https://sre.google/sre-book/load-balancing-datacenter/)

## Next
→ [005 · Queues and async processing](../../2-intermediate/005-queues-and-async-processing/)
