# 002 · Caching strategies

> Track: `system-design` · Level: beginner · Time: ~25 min

## Why it matters (2 min)
Caching is the cheapest big performance win in backend systems, and the source of some of the nastiest bugs: stale balances, thundering herds, data that "comes back" after deletion. Choosing *what* to cache, *for how long*, and *how to invalidate it* depends on business tolerance for staleness, which only you and your product team can decide.

## Core concepts (8–10 min)

**Why it works.** Access patterns are skewed: a small share of keys gets most of the reads. Keep those in memory (~0.5 ms) instead of hitting the database (~5–20 ms).

**Effective latency** = hit_ratio × cache_time + (1 − hit_ratio) × (cache_time + db_time)

With cache = 1 ms and DB = 20 ms: 90% hits → ~3 ms average, 99% → ~1.2 ms. **Hit ratio is everything.**

**Patterns:**

| Pattern | How | Good for | Watch out |
|---|---|---|---|
| **Cache-aside** (lazy) | App reads the cache; on a miss, reads the DB and fills the cache | Most read-heavy data; the default | First request is slow; stale until TTL expires or you invalidate |
| **Write-through** | App writes to the cache and the DB together | Data read right after it's written | Every write pays twice; caches data nobody reads |
| **Write-behind** | Write to the cache, flush to the DB asynchronously | Very high write rates (counters) | Data loss if the cache dies before flushing |
| **Read-through** | The cache library loads from the DB itself | Same as cache-aside, less app code | Coupling to the cache layer |

**Invalidation.** Two options: **TTL** (simple; staleness bounded by the TTL) or **explicit delete on write** (fresher; easy to miss a code path). Common practice: delete on write *and* a TTL as a safety net. Prefer *deleting* the key over *updating* it, because concurrent updates can race and leave old data behind.

**Classic failure modes:**
- **Thundering herd / stampede:** a hot key expires and 10,000 requests hit the DB at once. Fixes: request coalescing (one request reloads, the others wait), jittered TTLs, refreshing ahead of expiry.
- **Cache penetration:** requests for keys that don't exist always miss. Fix: cache the "not found" result briefly.
- **Cold start:** an empty cache after a deploy or restart sends full traffic to the DB. Fix: warm it up, or roll out gradually.

**Layers:** browser → CDN → reverse proxy → app memory → Redis/Memcached → DB buffer cache. Cache as close to the user as the data's staleness tolerance allows.

## Hands-on (10–15 min)
Fill in `exercise/worksheet.md`, then compare with `solution/worksheet.md`.

## Check yourself
1. DB latency is 10 ms, cache latency 1 ms. What's the average latency at an 80% hit ratio?
2. Why delete the cache key on update rather than writing the new value to it?
3. A popular product's cache entry expires and the database CPU spikes to 100%. What happened, and what's one fix?

<details>
<summary>Answers</summary>

1. 0.8 × 1 + 0.2 × (1 + 10) = 0.8 + 2.2 = **3 ms**.
2. Two concurrent writers can set the cache in the opposite order from the DB commits, leaving stale data indefinitely. Deleting means the next read loads the committed truth.
3. A cache stampede. Fixes: request coalescing / single-flight, a lock around reloading, refreshing hot keys before they expire, or jittered TTLs.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (skew and the working set, effective latency, caching patterns, invalidation, failure modes, cache layers), each with a drill
- [AWS: caching best practices](https://aws.amazon.com/caching/best-practices/)
- [Scaling Memcache at Facebook (paper)](https://www.usenix.org/system/files/conference/nsdi13/nsdi13-final170_update.pdf)

## Next
→ [003 · Client-server and HTTP](../003-client-server-and-http/)
