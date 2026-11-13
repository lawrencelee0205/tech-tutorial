# 007 · Deep dive: Rate limiting

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small design or estimation task that extends `exercise/worksheet.md`. Write your answer on paper or under a "Drills" heading in your copy of the worksheet, then check it against the criteria given with the drill (expected numbers are included where there is one right answer).

All latency and throughput figures below are approximate, order-of-magnitude values. Measure your own system before relying on them.

Contents:
1. [Algorithms](#1-algorithms)
2. [What and where to limit](#2-what-and-where-to-limit)
3. [Distributed limits](#3-distributed-limits)
4. [Telling the client](#4-telling-the-client)

---

## 1. Algorithms

### Token bucket without a timer
A naive token bucket "adds tokens every second" with a background job. Real implementations don't: they store two numbers per key and refill lazily when a request arrives.

```python
def allow(bucket, now, capacity, rate):
    elapsed = now - bucket.last
    bucket.tokens = min(capacity, bucket.tokens + elapsed * rate)
    bucket.last = now
    if bucket.tokens >= 1:
        bucket.tokens -= 1
        return True
    return False
```

State per key: `tokens` (a float) and `last` (a timestamp). An idle key costs nothing until its next request. A key that has been idle long enough can be deleted, because a missing key is the same as a full bucket.

### GCRA: a token bucket in one number
The Generic Cell Rate Algorithm (from ATM networking) gives the same decisions as a token bucket but stores only one timestamp per key, the *theoretical arrival time* (TAT).

```
T   = 1 / rate                  emission interval (0.2 s for 5/s)
tau = (capacity - 1) * T        how far ahead of schedule a client may run

on request at time now:
    tat = max(TAT, now)
    if tat - now > tau: reject   (optionally: Retry-After = tat - now - tau)
    else:               TAT = tat + T; allow
```

One value per key makes GCRA convenient in Redis, and it gives you an exact `Retry-After` for free. The `redis-cell` module and several gateway libraries use it.

### Sliding window counter, precisely
Keep the count for the current fixed window and the previous one. With limit *L*, window length *W*, and *e* seconds elapsed in the current window:

```
estimate = current + previous * (W - e) / W
```

Be explicit about whether `current` includes the request being checked. A common convention: allow if `current + 1 + previous * (W - e) / W <= L`. Different conventions shift the answer by one request, which matters only in tests. Pick one and write it down.

### Leaky bucket: two different things
The name covers two designs, and people mix them up:

| Variant | Behaviour | Example |
|---|---|---|
| Leaky bucket as a **meter** | Same decisions as a token bucket; excess is rejected | Most API limiters |
| Leaky bucket as a **queue** | Excess waits in a bounded queue and drains at a fixed rate; only overflow is rejected | NGINX `limit_req` without `nodelay`, traffic shaping in front of a fragile downstream |

The queue version smooths output but adds latency. A request that waits 4 s in the limiter and then times out at the client has wasted capacity twice.

### NGINX as a worked example
```nginx
# 10 MB of shared memory keyed by client IP, 10 requests/s on average
limit_req_zone $binary_remote_addr zone=perip:10m rate=10r/s;

server {
    location /api/ {
        limit_req zone=perip burst=20 nodelay;  # allow bursts of 20 without queueing
        limit_req_status 429;                   # the default is 503
    }
}
```

Two gotchas. First, NGINX rejects with `503` unless you set `limit_req_status`, which tells clients "the server is broken" instead of "you are over quota". Second, the zone is per NGINX instance: five NGINX nodes behind a load balancer give each IP up to five times the configured rate (section 3).

### Choosing an algorithm

| Need | Choose |
|---|---|
| Simple per-key quota, bursts OK | Token bucket or GCRA |
| Quota phrased "N per calendar minute/day" for billing | Fixed window (matches the invoice) |
| Smooth "per minute" limit, cheap | Sliding window counter |
| Exact audit of every request | Sliding window log (only for low limits) |
| Protect a fragile downstream from bursts | Leaky bucket as a queue, with a short max wait |

**Drill:** use the worksheet's bucket (capacity 20, refill 5 tokens/s), starting full at t = 0. Requests arrive as: 50 at t = 0, 3 at t = 1 s, 20 at t = 3 s, 25 at t = 10 s. How many are allowed in each burst? Then compute the GCRA parameters *T* and *tau* for the same limit and re-run the trace with the GCRA rules. Finally, for the worksheet's sliding window question (limit 100/min, previous minute 100), work out the highest request number that still passes at 45 s into the current minute, using the "`current + 1`" convention above.
*Check:* allowed counts are 20, 3, 12, 20 for both algorithms; *T* = 0.2 s and *tau* = 3.8 s; at 45 s the previous window weighs 25, so request number 75 passes and 76 is rejected.

---

## 2. What and where to limit

### Limit the scarce resource
"Requests per second" is only the right unit when every request costs about the same.

| Scarce resource | Limit by | Typical endpoint |
|---|---|---|
| CPU/DB time, cheap requests | Requests per second or minute | `GET /products` |
| Worker slots on slow requests | **Concurrent in-flight requests** | Reports, exports, LLM streaming |
| Spend or model capacity | **Tokens per minute**, daily spend | LLM calls |
| Bandwidth or storage | Bytes per minute, total size | Uploads |
| Security attempts | Failures per account and per IP | Login, password reset, OTP |

### Concurrency limits and Little's law
Little's law ties the three numbers together: **in-flight = arrival rate × time per request**. A concurrency limit therefore caps throughput automatically when requests get slower, which a requests-per-second limit does not.

Example: reports take ~20 s. A global limit of 20 in flight allows at most 20 / 20 s = 1 report/s. If the database slows down and reports take 40 s, the same limit drops throughput to 0.5/s, which is exactly the back-pressure you want. A "60 per minute" limit would keep admitting new reports into an already struggling database.

Adaptive limiters go one step further and adjust the concurrency limit from measured latency (similar to TCP congestion control). Netflix's open-source `concurrency-limits` library is one example.

### Token-based limits for LLM calls
You don't know the output length until the call finishes. The usual pattern:
1. **Reserve** input tokens plus `max_tokens` before the call.
2. Call the model.
3. **Refund** the unused part of the reservation when the real usage comes back.

Without the reservation step, 50 concurrent requests can all pass a check that only one of them should have passed.

### Where each limit lives

| Layer | Keyed by | Purpose | Notes |
|---|---|---|---|
| CDN / edge | IP, ASN, country | Cheap rejection of floods and scrapers | IPs are shared (offices, mobile carrier NAT) and rotate (botnets) |
| API gateway | API key, tenant, user | Product quotas, fairness | Needs authenticated identity, so runs after auth |
| Inside each service | Calling service, endpoint | Self-protection, load shedding | Protects against your *own* services too |
| Outbound client | Vendor account | Stay under a third party's quota | Shared across all your instances, so usually central |

### Picking the key
- **IP alone** punishes everyone behind one NAT and barely slows an attacker with many IPs.
- **API key or tenant** is fair for paid quotas, but one tenant can still starve its own users. Add a per-user limit inside the tenant limit when that matters.
- **Account plus IP** for login: per-account stops guessing one password; per-IP stops credential stuffing across many accounts.
- **Hierarchical limits** (global > tenant > user > endpoint) are common. A request must pass every level, so check the cheapest and most-likely-to-reject first.

**Drill:** extend worksheet section 5. (a) For `GET /reports/annual`, the database can run 20 heavy report queries at once and each takes ~20 s. What is the maximum report throughput per minute? With a per-customer cap of 2 in flight, how many reports per minute can one customer run? (b) For `POST /v1/chat`, a tenant has a limit of 100,000 tokens per minute and a typical call uses 6,000 input tokens with `max_tokens` = 300. With the reserve-then-refund pattern, how many calls per minute can start? If the actual output averages 150 tokens, how many tokens per minute are actually consumed at that call rate?
*Check:* (a) 1 report/s = 60/min globally, 2 / 20 s = 6/min per customer. (b) 100,000 / 6,300 ≈ 15.9, so 15 calls can start per minute; they consume about 15 × 6,150 ≈ 92,000 tokens/min. Your answer should note that reservations make the limiter slightly conservative, and that's the safe direction.

---

## 3. Distributed limits

### Atomicity in Redis
Read-modify-write from the application ("`GET`, compare, `SET`") is a race: two instances read 99, both allow, and the counter ends at 100 after 101 requests. Do the whole check in one atomic step. The simplest version is a fixed window in a Lua script:

```lua
-- KEYS[1] = "rl:{key}:202611131204"   ARGV[1] = window length in seconds
local n = redis.call('INCR', KEYS[1])
if n == 1 then
  redis.call('EXPIRE', KEYS[1], ARGV[1])
end
return n   -- the caller allows the request if n <= limit
```

Why a script and not two commands: if the client crashes between `INCR` and `EXPIRE`, the key never expires and that client is locked out forever. A script runs atomically on the Redis server.

Token bucket and GCRA scripts follow the same shape: read state, compute, write state, return the decision, all inside one script. Gotchas:
- **Time source.** Pass `now` from the caller *or* read Redis's clock, but be consistent. App servers with skewed clocks give inconsistent refills.
- **Redis Cluster.** A script may only touch keys in one hash slot. Put the limiter key in braces (`rl:{tenant42}:...`) so related keys share a slot.
- **TTL on every key**, so idle keys clean themselves up and memory tracks active keys, not all keys ever seen.

### Cost and capacity
A Redis round trip inside one data centre is roughly 0.5–1 ms (approximate). A single Redis node handles on the order of 100k simple operations per second. Both numbers set the design:

| Approach | Redis ops per request | Accuracy | Dependency |
|---|---|---|---|
| Central check per request | 1 | Exact | Every request needs Redis |
| Lease *k* tokens per round trip | 1/*k* | Over-admits at most *k* per instance per key | Redis only every *k* requests |
| Local limit only (*L* / *N*) | 0 | Wrong when traffic is uneven or *N* changes | None |

The **lease** (or batching) pattern is the usual hybrid: an instance takes, say, 10 tokens from the central bucket, spends them locally, and asks again when it runs out. Worst-case over-admission is instances × lease size per key, so keep leases small for small limits.

### Fail open or fail closed, concretely
Decide per limit, write it down, and test it:

| Limit protects | On limiter failure | Fallback |
|---|---|---|
| General API capacity | Fail open | Local per-instance limit (*L* / *N*) |
| Login / OTP brute force | Fail closed or conservative local limit | Lower local limit, CAPTCHA |
| Paid vendor or LLM spend | Fail closed above a spend floor | Hard local cap per instance |
| A fragile database | Fail closed | Concurrency limit in each instance |

Also put a **timeout** on the limiter call (a few ms). A slow Redis that never errors is worse than a dead one: every request waits for it.

### Multi-region
A global limit across regions means cross-region round trips (tens to hundreds of ms, approximate). Most systems split the quota per region (or sync counters asynchronously) and accept that a client hitting two regions at once may briefly get more than its limit.

**Drill:** take worksheet section 3 (10 instances, 1,000 requests/min per key, 50,000 requests/s total) and design the lease variant. (a) With a lease size of 10 tokens, how many Redis operations per second does the platform generate? (b) What is the worst-case over-admission for one key in one minute, if every instance holds an unused lease? (c) Autoscaling takes you to 40 instances. Recompute (b), and say whether a lease of 10 is still acceptable for a customer whose limit is 60/min.
*Check:* (a) ~5,000 ops/s. (b) 10 × 10 = 100 extra requests (10% of the limit). (c) 40 × 10 = 400 extra, which is more than six times a 60/min limit, so small limits need small leases (or lease size proportional to the limit). Your answer should mention that local fallback numbers must also be recomputed when the instance count changes.

---

## 4. Telling the client

### Status codes and headers
- **`429 Too Many Requests`** (RFC 6585): this client is over its quota.
- **`503 Service Unavailable`**: the server is overloaded, regardless of who is asking.
- **`Retry-After`** (RFC 9110) holds either a number of seconds (`Retry-After: 30`) or an HTTP date. Seconds are simpler and immune to client clock skew.
- **Quota headers.** Many APIs send `X-RateLimit-Limit`, `X-RateLimit-Remaining` and `X-RateLimit-Reset` (GitHub, for example). The IETF `RateLimit` header fields are still an Internet-Draft at the time of writing and their names changed between draft versions, so check the current draft before adopting them.
- Put a machine-readable reason in the body (`"code": "rate_limited", "limit": "tokens_per_minute"`), so clients can tell which of several limits they hit.

```http
HTTP/1.1 429 Too Many Requests
Retry-After: 7
Content-Type: application/json

{"error": {"code": "rate_limited", "limit": "requests_per_minute", "retry_after_s": 7}}
```

### Backoff with jitter
With *base* 1 s and *cap* 30 s, attempt *n* (starting at 0) waits:

| Strategy | Wait before retry *n* | Effect |
|---|---|---|
| Fixed | 1 s | Synchronized waves forever |
| Exponential | min(cap, base × 2^n) | Fewer retries, still synchronized |
| **Full jitter** | random(0, min(cap, base × 2^n)) | Spreads retries evenly; usually the best default |
| Equal jitter | half fixed + half random | Guarantees a minimum wait |

When the server sends `Retry-After`, treat it as the *minimum* wait and add jitter on top.

### Retry budgets and client-side throttling
Backoff limits retries per request, but a fleet of clients can still multiply load during an incident. Two well-known controls from Google's SRE book:
- **Retry budget**: retries may be at most ~10% of requests (per client or per process). Above that, fail fast.
- **Adaptive throttling**: each client tracks `requests` and `accepts` over the last couple of minutes and rejects locally with probability `max(0, (requests − K × accepts) / (requests + 1))`, with *K* ≈ 2. When the backend rejects most traffic, clients stop sending most of it without waiting for a round trip.

### Make it debuggable
- Log every rejection with the key, the limit name and the remaining budget, and emit a metric per limit. "Why am I getting 429s?" is a common support ticket.
- Publish your limits in the API docs, in the same form you enforce them (section 1 of the worksheet showed that "5/s, burst 20" is not "300/min").
- Give each tenant a dashboard or a header showing remaining quota, so they can self-throttle before you do it for them.

**Drill:** revisit worksheet section 4 (10,000 clients rejected at 12:00:00). The endpoint can absorb 2,000 requests/s on top of normal traffic. (a) If the server returns `Retry-After` uniformly random between 1 and 10 s, what is the expected retry rate, and does it fit? (b) What is the smallest jitter window *W* (seconds) that keeps retries at or below 50% of the spare capacity? (c) With full jitter, base 1 s and cap 30 s, what is the longest a client can wait before its 4th retry (n = 3), and before its 7th (n = 6)?
*Check:* (a) 10,000 / 9 s ≈ 1,100/s, which fits under 2,000/s. (b) 10,000 / *W* ≤ 1,000, so *W* ≥ 10 s. (c) min(30, 8) = 8 s; min(30, 64) = 30 s (the cap). Your answer should also mention a retry budget, so the SDK stops retrying instead of retrying forever.

---

## Further reading
- [RFC 6585, section 4: 429 Too Many Requests](https://www.rfc-editor.org/rfc/rfc6585#section-4)
- [RFC 9110: HTTP Semantics (Retry-After)](https://www.rfc-editor.org/rfc/rfc9110#field.retry-after)
- [AWS Architecture Blog: Exponential backoff and jitter](https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/)
- [Google SRE book: Handling overload](https://sre.google/sre-book/handling-overload/)
- [NGINX: ngx_http_limit_req_module](https://nginx.org/en/docs/http/ngx_http_limit_req_module.html)
- [Redis: scripting with Lua](https://redis.io/docs/latest/develop/interact/programmability/eval-intro/)

Back to [the lesson](README.md).
