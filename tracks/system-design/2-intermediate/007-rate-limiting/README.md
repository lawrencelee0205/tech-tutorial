# 007 · Rate limiting

> Track: `system-design` · Level: intermediate · Time: ~25 min

## Why it matters (2 min)
Every public API eventually meets a buggy retry loop, a scraper or a customer who runs a migration against production. Rate limits protect your capacity, keep one tenant from starving the others, and cap costs (an LLM endpoint without limits is an open wallet). The algorithm is the easy part; choosing *what* to limit (requests, tokens, concurrency), *per whom*, *how strictly*, and what happens when the limiter itself fails are product and reliability decisions.

## Core concepts (8–10 min)

**Algorithms:**

| Algorithm | How | Pros | Cons |
|---|---|---|---|
| Fixed window | Counter per key per minute, reset at :00 | Trivial, 1 counter | Boundary burst: 100 at 0:59 + 100 at 1:00 = 2× the limit in 2 s |
| Sliding window log | Store each request timestamp, count the last 60 s | Exact | Memory per request; expensive at high limits |
| Sliding window counter | Current count + previous window's count × the share of it still inside the window | ~Exact, 2 counters | Approximate (assumes even spread in the previous window) |
| **Token bucket** | Bucket of capacity *B* refills at *r* tokens/s; each request takes 1 | Allows bursts up to *B*, average rate *r*; 2 numbers per key | Two parameters to tune |
| Leaky bucket | Requests drain from a queue at a fixed rate | Smooth output to a fragile downstream | Adds queueing delay |

```
token bucket, B = 20, r = 5/s
   [●●●●●●●●●●●●●●●●●●●●]  ← full: a burst of 20 passes instantly
   [                    ]  ← empty: now only 5 req/s pass, the rest get 429
```

**Where to limit:** at the edge/API gateway (cheap rejection, per IP / API key), in each service (protect itself, per caller), and at outbound calls (stay under a vendor's quota). Limit by what's scarce: requests/s, **concurrent** requests for slow endpoints, **tokens/min** for LLM calls, bytes for uploads.

**Distributed limits.** With 10 API instances, a per-key limit needs shared state:
- *Central store* (Redis `INCR`/Lua script, atomic per key): accurate, adds ~0.5–1 ms and a dependency. Decide **fail open** (allow traffic if Redis is down; protects availability) vs **fail closed** (reject; protects a fragile backend or a cost budget).
- *Local limits* (limit / N per instance): no dependency, but inaccurate when traffic isn't spread evenly.
- *Hybrid*: local buckets that sync with the central store every few hundred ms. Most large systems accept slight over-admission for speed.

**Telling the client.** Return **`429 Too Many Requests`** with **`Retry-After: <seconds>`** (and optionally `RateLimit-*` headers showing limit/remaining/reset). Clients should honor it and back off **exponentially with jitter**; without jitter, rejected clients retry in synchronized waves. Use `503` instead when the *server* is overloaded rather than the client over quota.

## Hands-on (10–15 min)
Fill in `exercise/worksheet.md`, then compare with `solution/worksheet.md`.

## Check yourself
1. A token bucket has capacity 10 and refills 2 tokens/s. A client that's been idle sends 30 requests at once. How many succeed? How long until it can burst 10 again?
2. Why does a fixed-window limit of 100/min allow ~200 requests in two seconds?
3. Your Redis-backed limiter's Redis goes down. When would you fail open, and when fail closed?

<details>
<summary>Answers</summary>

1. **10** succeed, 20 get `429`. Refilling 10 tokens at 2/s takes **5 s**.
2. 100 at the end of one window and 100 at the start of the next both fit their own windows. Sliding windows or token buckets fix it.
3. Fail **open** for general API protection, where an outage of the limiter shouldn't become an outage of the product. Fail **closed** (or fall back to conservative local limits) where the limit protects something fragile or costly: login brute-force protection, paid third-party/LLM spend, a database that falls over without it.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (algorithms, what and where to limit, distributed limits, telling the client), each with a drill
- [Stripe: Scaling your API with rate limiters](https://stripe.com/blog/rate-limiters)
- [Cloudflare: How we built rate limiting capable of scaling to millions of domains](https://blog.cloudflare.com/counting-things-a-lot-of-different-things/)

## Next
→ [008 · Sharding and partitioning](../008-sharding-and-partitioning/)
