# Worksheet: caching decisions (solution)

## 1. Do the math
- 70%: 0.7 × 1 + 0.3 × 16 = 0.7 + 4.8 = **5.5 ms**
- 95%: 0.95 × 1 + 0.05 × 16 = 0.95 + 0.8 = **1.75 ms**
- DB can take 2,000 of 20,000 QPS, so misses must be ≤ 10%: hit ratio **≥ 90%**. Note that a cold cache after a restart (0% hits) would send 10× the DB's capacity: plan for warm-up.

## 2. Choose a strategy
a) **Catalog:** cache-aside, TTL of hours, delete on admin edit. Also put a CDN in front of images and maybe the whole rendered page. Staleness of minutes is fine.

b) **Balance:** usually **don't cache**, or read from the primary right after a transfer ("read your own writes"). Showing a stale balance after a transfer causes support tickets and distrust. Correctness beats speed here.

c) **Scoreboard:** short TTL (1–2 s) at the CDN or edge, or push updates (WebSocket/SSE) from one cached value. 1M viewers must not mean 1M DB reads; a tiny staleness window is acceptable.

d) **Likes:** write-behind / aggregation: increment a counter in Redis, flush to the DB periodically. Show an approximate count ("12.3K"). Exact real-time accuracy isn't worth 5,000 DB writes per second on one row (lock contention).

e) **Session:** store in Redis with a TTL equal to the session timeout. Write-through on login, delete on logout. Losing Redis means users log in again, so decide whether that's acceptable or replicate it.

## 3. Debug it
The old-format objects were still cached with a **1-hour TTL**. New code couldn't parse them until they expired. Prevent it:
- **Version the cache key** (`product:v2:{id}`), so new code never reads old entries
- Make the reader tolerant (handle old and new formats) during rollout
- Treat cache schema changes like database migrations
