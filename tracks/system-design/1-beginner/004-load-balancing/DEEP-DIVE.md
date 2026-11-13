# 004 · Deep dive: Load balancing

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a short written design or calculation extending `exercise/worksheet.md` (the 12,000 req/s e-commerce API across 3 AZs). Each drill has a **Check** block with expected answers and criteria.

Capacities and timings here are **approximate**. Where a default belongs to a specific product (AWS ELB, Envoy, Kubernetes), the product is named; check its current docs before relying on it.

Contents:
1. [L4 vs L7 load balancers](#1-l4-vs-l7-load-balancers)
2. [Balancing algorithms](#2-balancing-algorithms)
3. [Health checks and draining](#3-health-checks-and-draining)
4. [Sticky sessions vs stateless services](#4-sticky-sessions-vs-stateless-services)
5. [Capacity with a failure domain gone](#5-capacity-with-a-failure-domain-gone)

---

## 1. L4 vs L7 load balancers

### How an L4 balancer forwards
An L4 balancer picks a backend when a connection opens and then forwards that connection's packets. Common modes:
- **NAT / proxy**: the balancer rewrites addresses; replies flow back through it.
- **Direct server return (DSR)**: requests go through the balancer, replies go straight from the backend to the client. Useful when responses are much larger than requests (video). Used by IPVS and some hardware balancers.

It sees no HTTP, so it can't retry a failed request, route by path or read headers. It is cheap and fast and works for any TCP or UDP protocol.

### How an L7 balancer forwards
An L7 balancer (a reverse proxy) **terminates** the client's connection, parses each HTTP request, and sends it over its own pool of connections to backends. That gives it per-request routing, retries, header rewriting and TLS termination. It also means:
- The backend sees the **balancer's IP**, not the client's. The client IP travels in `X-Forwarded-For` (or the standard `Forwarded` header, RFC 7239). Trust it only from your own proxies, because clients can set it too.
- L4 balancers that proxy can pass the client IP with the **PROXY protocol** (from HAProxy), which the backend must be configured to expect.
- Two sets of timeouts now exist: client ↔ balancer and balancer ↔ backend. An idle timeout on the balancer (AWS ALB defaults to 60 s) cuts long requests and idle keep-alive connections.

### Making the balancer itself redundant
- **Floating IP** shared by a pair with VRRP (for example, keepalived): the standby takes the IP when the active one dies.
- **Anycast**: many balancer sites announce the same IP; internet routing sends each client to the nearest. How large CDNs and DNS providers work.
- **DNS** listing several balancer IPs: simple, but failover depends on DNS TTLs and client behaviour.
- **Managed cloud balancers**: redundancy handled by the provider, across zones.

### Client-side balancing
In service meshes and gRPC, the *client* can hold connections to every backend and balance requests itself, using a list from service discovery. No extra hop, per-request balancing even over HTTP/2. The cost: every client needs the logic and the current backend list.

**Drill:** an internal gRPC service has **6 backends** behind an L4 balancer. **4 client pods** each keep one long-lived HTTP/2 connection, and they send **6,000 req/s** in total, evenly. (a) How is load spread across the 6 backends? (b) What does it look like with an L7 HTTP/2-aware balancer? (c) Give two other fixes that keep the L4 balancer.

<details>
<summary>Check</summary>

- (a) At most 4 backends get a connection, ~**1,500 req/s each**; at least 2 sit idle. If two clients land on the same backend, it gets 3,000 req/s. Adding backends doesn't help.
- (b) Per-request balancing: ~**1,000 req/s per backend**.
- (c) Any two of: client-side balancing with connections to every backend; several connections per client; a server-side maximum connection age (gRPC supports `MAX_CONNECTION_AGE`) so clients reconnect and redistribute over time.

</details>

---

## 2. Balancing algorithms

### More than "pick the next one"
| Algorithm | Needs | Behaves well when | Fails when |
|---|---|---|---|
| Round robin | nothing | uniform requests, equal servers | request cost varies; one slow server still gets its full share |
| Weighted round robin | static weights | known unequal server sizes | real capacity drifts from the weights |
| Least connections | connection counts | long-lived connections (WebSockets) | connections ≠ load (one connection, many requests) |
| Least outstanding requests | in-flight request counts (L7) | mixed request cost | each balancer sees only its own traffic |
| Power of two choices (P2C) | load of 2 random backends | many balancers, no shared state | small fleets (choice of 2 out of 3 adds little) |
| Latency-weighted (EWMA) | recent latency per backend | heterogeneous or noisy backends | can over-react to brief blips |
| Consistent hashing | a key | cache affinity (lesson 008) | hot keys overload one server |

### Why power of two choices works
Pure random placement leaves some backends much busier than others by chance. Picking the less loaded of **two** random backends removes most of that imbalance, a classic result by Mitzenmacher. It needs only local information, so it works with dozens of independent balancers, where "least loaded overall" would need coordination. Envoy and several service meshes use variants of it.

### Slow start for new backends
A fresh instance has cold caches, a cold JIT and no open DB connections. With least-connections it looks like the *least loaded* backend and gets flooded. Many balancers offer a **slow-start** window (for example, AWS ALB and Envoy) that ramps traffic up over tens of seconds.

### Gotcha: the fast-failing backend
A backend that returns `500` in 1 ms finishes requests faster than healthy ones, so least-connections and latency-based algorithms send it *more* traffic. One broken instance can then fail a large share of requests. Pair these algorithms with **outlier detection** on error rate (section 3).

**Drill:** worksheet 3c: most requests take 10 ms, `/reports` takes about **20 s**. Take **10 servers**, **1,000 req/s** total, each server runs at most **50** requests concurrently, and **1%** of requests are reports. (a) With round robin, how many requests are in flight per server on average (use Little's Law from lesson 001)? (b) What happens if reports grow to **3%**? (c) You move reports to their own pool. How many concurrent report slots does it need at 3%, with 50% headroom?

<details>
<summary>Check</summary>

- (a) Per server: 100 req/s. Reports: 1/s × 20 s = **20** in flight; fast requests: 99/s × 0.01 s ≈ **1**. About 21 of 50 slots. Round robin's variance means some servers will occasionally hit 30+.
- (b) Reports: 3/s × 20 s = **60** per server > 50 slots. Fast requests queue behind reports and the whole API slows down. Least outstanding requests delays this but can't fix it.
- (c) 30 reports/s × 20 s = 600 in flight, × 1.5 ≈ **900 slots**. Or make reports async (lesson 005) and size workers by throughput instead.

</details>

---

## 3. Health checks and draining

### Active check parameters
| Parameter | Typical value | Effect |
|---|---|---|
| Interval | 5–30 s | lower = faster detection, more check traffic |
| Timeout | 2–5 s | must be shorter than the interval |
| Unhealthy threshold | 2–5 failures | detection ≈ interval × threshold |
| Healthy threshold | 2–5 successes | how quickly a recovered instance returns |

Asymmetric thresholds help: eject fairly quickly, and re-admit slowly so a flapping instance doesn't bounce in and out.

### Liveness, readiness, startup (Kubernetes names)
- **Liveness**: is the process stuck? Failing it **restarts** the container. Keep it trivial; a liveness check that calls the database restarts your whole fleet during a DB blip.
- **Readiness**: should this instance get traffic now? Failing it **removes** the pod from Service endpoints without restarting it.
- **Startup**: holds off the other probes until a slow-starting app is up, so it isn't killed while booting.

### Passive checks: outlier detection
The balancer watches real responses and ejects a backend after, say, 5 consecutive 5xx or timeouts, for a period that grows with repeated ejections. Envoy calls this outlier detection, and it caps the share of hosts that may be ejected at once (`max_ejection_percent`), so a global problem doesn't eject everything.

### Failing open
If every backend is marked unhealthy, a balancer that serves nothing turns a partial outage into a total one. Some balancers **fail open** in that case and send traffic to all targets anyway; AWS ALB documents this behaviour, for example. Know what yours does.

### Graceful draining on shutdown
Removing an instance should not drop in-flight requests:
1. The instance gets a stop signal and **starts failing readiness** (or is deregistered).
2. It keeps serving while the balancer notices and stops sending new requests (seconds, the detection time).
3. In-flight requests finish, bounded by a drain timeout (AWS calls it the deregistration delay, 300 s by default).
4. Then the process exits.

Skipping step 2 is the classic cause of a burst of `502`s on every deploy.

**Drill:** redo worksheet part 2 (10 instances, 1,000 req/s each, one instance hangs). Add outlier detection that ejects after **5 consecutive timeouts**, with a request timeout of **2 s**, and keep the active checks (5 s × 3). (a) How long until the hung instance is ejected now? (b) How many requests fail or hang? (c) If idempotent requests are retried once on another backend, how many reach the user as errors? (d) Why should `max_ejection_percent` be well under 100%?

<details>
<summary>Check</summary>

- (a) The first 5 requests time out after **~2 s**, so ejection happens at ~2 s instead of ~15 s.
- (b) About 1,000 req/s × 2 s = **~2,000** requests hang for up to 2 s, versus ~15,000 without outlier detection.
- (c) Retried idempotent requests succeed on a healthy backend, so only the **non-idempotent** share fails (for example, `POST`s without an idempotency key). Answers that note retries add load (retry budget) get full marks.
- (d) If a shared dependency fails, every backend times out; ejecting all of them leaves nothing. The cap keeps most of the fleet in rotation.

</details>

---

## 4. Sticky sessions vs stateless services

### How stickiness is implemented
- **Balancer cookie**: the balancer sets a cookie naming the backend. Works for browsers; breaks for clients that drop cookies.
- **Application cookie**: the balancer hashes an existing session cookie.
- **Source IP hash**: no cookie needed, but thousands of users behind one corporate NAT or mobile carrier gateway share an IP, and a phone changes IP when it switches networks.

### Where session state can live
| Option | Pros | Cons |
|---|---|---|
| Server memory + sticky sessions | fastest, no extra hop | lost on deploy or crash, uneven load |
| Redis / Memcached | ~1 ms, any instance can serve | another dependency; replicate it if loss matters |
| Database | durable, queryable | slower, adds load to the primary |
| Signed token in a cookie (e.g. a JWT) | no server state at all | size limits (~4 KB per cookie), hard to revoke before expiry, data visible to the client unless encrypted |

A common split: a short-lived signed token for identity, plus server-side storage for anything large, mutable or revocable, such as the cart.

### When stickiness is legitimate
Some workloads are stateful by nature: WebSocket connections, long-running streams, game servers, in-memory sharded caches. Make the stickiness explicit (consistent hashing on a key), plan for rebalancing when instances come and go, and make clients reconnect gracefully.

**Drill:** apply worksheet part 5's fix. Assume **2M active carts**, **2 KB** each, carts kept for **30 days** of inactivity, and that every API request at the **12,000 req/s** peak reads the session (one Redis `GET`), while 5% of requests also write the cart. (a) How much Redis memory, with 30% overhead? (b) What Redis ops/s at peak, and can one instance handle it? (c) What happens to carts if the Redis primary dies, and what would you configure? (d) How does the design change for logged-in users who expect their cart on every device?

<details>
<summary>Check</summary>

- (a) 2M × 2 KB = 4 GB, × 1.3 ≈ **5.2 GB**.
- (b) 12,000 reads + 600 writes ≈ **~12,600 ops/s**, far below the ~100,000 ops/s one instance can do (approximate, lesson 001). Memory, not throughput, drives sizing here.
- (c) Without a replica, carts are lost. Use a replica with automatic failover (for example, Redis Sentinel or a managed service), and accept that async replication can lose the last moments of writes.
- (d) Key carts by user ID and store them durably in the database (with Redis as a cache in front), not by session ID.

</details>

---

## 5. Capacity with a failure domain gone

### The general formula
With **Z** zones and a requirement of **N** instances to carry peak:

```
per zone = ceil(N / (Z − 1))
total    = Z × per zone
overhead = total / N − 1
```

| Zones | Overhead to survive one zone loss (approx.) |
|---|---|
| 2 | 100% |
| 3 | 50% (more with rounding up) |
| 4 | 33% |
| 6 | 20% |

### Other things that remove capacity
- **Deploys**: a rolling update that takes 25% of instances out at once is a planned 25% capacity loss. Prefer *surge* (start new instances before stopping old ones).
- **Autoscaling lag**: a new instance can take minutes to boot, warm up and pass health checks. Headroom must cover the traffic growth during that time.
- **Noisy neighbours and bad instances**: plan to lose an instance or two at any moment, independent of zones.

### Cross-zone balancing
If each zone's balancer node only sends to its own zone, unequal instance counts per zone mean unequal load. Cross-zone balancing spreads requests across all healthy instances but may add cross-zone data transfer cost on some clouds. On AWS, cross-zone balancing is on by default for ALB and off by default for NLB. Keep instance counts equal per zone either way.

**Drill:** start from the worksheet's answer: **24 instances, 8 per AZ**, 800 req/s each, peak 12,000 req/s. A rolling deploy takes **6 instances** (25%) out at once. (a) During the deploy at peak, is capacity enough with all AZs healthy? (b) What if an AZ fails mid-deploy (worst case: all 6 out-of-service instances in the other two AZs)? (c) Propose two deploy-process changes that survive (b). (d) With 4 AZs and 5 per AZ (20 total), repeat (b) for a deploy that takes out 25% (5 instances).

<details>
<summary>Check</summary>

- (a) 18 × 800 = **14,400** ≥ 12,000. Fine.
- (b) Remaining: 16 − 6 = 10 instances × 800 = **8,000** < 12,000. About a third of peak traffic fails or queues.
- (c) Any two of: surge instead of removing (`maxSurge` > 0, `maxUnavailable` = 0 in Kubernetes terms); deploy one AZ at a time with small batches; avoid deploying at peak; temporarily scale up before deploying.
- (d) 15 remaining after losing an AZ, minus up to 5 out for deploy = 10 × 800 = **8,000**. Same problem: the zone math only covers *one* failure at a time, and a deploy counts as one.

</details>

---

## Further reading
- [Sam Rose: Load balancing (interactive visual essay)](https://samwho.dev/load-balancing/)
- [Google SRE book: Load balancing in the datacenter](https://sre.google/sre-book/load-balancing-datacenter/)
- [Kubernetes docs: Configure liveness, readiness and startup probes](https://kubernetes.io/docs/tasks/configure-pod-container/configure-liveness-readiness-startup-probes/)
- [Envoy docs: Outlier detection](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/outlier)
- [AWS docs: Health checks for Application Load Balancer target groups](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/target-group-health-checks.html)

Back to [the lesson](README.md).
