# 002 · Deep dive: Caching strategies

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a short written design or calculation extending `exercise/worksheet.md` (the product page, the five data types, the one-hour crash). Each drill has a **Check** block with expected answers and criteria.

Latency and throughput figures here are **approximate orders of magnitude**. Code snippets are Python-style sketches using the `redis-py` client API (`r.get`, `r.set(..., ex=...)`) to make the mechanics concrete; they are not part of the exercise.

Contents:
1. [Why caching works: skew and the working set](#1-why-caching-works-skew-and-the-working-set)
2. [Effective latency and database load](#2-effective-latency-and-database-load)
3. [Caching patterns](#3-caching-patterns)
4. [Invalidation](#4-invalidation)
5. [Classic failure modes](#5-classic-failure-modes)
6. [Cache layers and HTTP caching](#6-cache-layers-and-http-caching)

---

## 1. Why caching works: skew and the working set

### Skewed access
Real traffic is rarely uniform. Popularity of products, posts and pages roughly follows a power law (often modelled as a Zipf distribution): a few items get a huge share of reads and a long tail gets almost none. That's why a cache holding a small fraction of the data can serve most requests.

### Size the cache from the working set, not the dataset
The **working set** is the data read within a period that matters (an hour, a day). Estimate it, then add headroom:

```
cache memory ≈ hot items × (value size + key + per-entry overhead)
```

Per-entry overhead in Redis or Memcached is tens of bytes plus allocator rounding. For small values it can be a large share of the total, so don't assume memory = sum of value sizes.

### Eviction policies
When the cache is full, something must go.

| Policy | Evicts | Good for |
|---|---|---|
| LRU (least recently used) | the entry untouched for longest | general default; recency predicts reuse |
| LFU (least frequently used) | the entry used least often | stable popularity; resists one-off scans |
| TTL-based | entries closest to expiry | data with natural freshness limits |
| Random | any entry | cheap; surprisingly decent |

Redis approximates LRU and LFU by sampling keys rather than tracking exact order. Its setting is `maxmemory-policy`, with options such as `allkeys-lru`, `allkeys-lfu` and `volatile-ttl`. **The default is `noeviction`**: when memory is full, writes fail with an error instead of evicting. For a pure cache you almost always want an `allkeys-*` policy.

### Gotchas
- **Scans pollute LRU.** A nightly job that reads every product once pushes the hot set out. LFU, or a separate cache for batch work, avoids it.
- **One big value can hurt more than many small ones.** A 5 MB cached blob takes milliseconds to transfer and blocks a single-threaded server while it is copied. Keep values small or split them.

**Drill:** the worksheet's product page reads from a catalog of **2M products**, each cached object **4 KB**. Assume the hottest **5%** of products receive **90%** of reads. (a) How much memory does caching just the hot set take (add ~25% for overhead)? (b) The whole catalog? (c) What is the best hit ratio you can expect from the hot-set cache alone, and does that meet the worksheet's 90% requirement?

<details>
<summary>Check</summary>

- (a) 2M × 5% = 100,000 items × 4 KB = 400 MB, × 1.25 ≈ **500 MB**. Fits easily in one instance.
- (b) 2M × 4 KB = 8 GB, × 1.25 ≈ **10 GB**. Also feasible on one large instance, so you might cache everything.
- (c) About **90%**, which is exactly the minimum from worksheet part 1: no safety margin. Either cache more of the tail or add capacity to the DB. Noticing the zero margin is the point.

</details>

---

## 2. Effective latency and database load

### Two numbers, two formulas
```
average latency ≈ hit × cache_time + miss × (cache_time + db_time)
database QPS    = total QPS × miss ratio
```

The second formula is usually the one that matters. Going from 90% to 99% hits barely changes average latency (~3 ms → ~1.2 ms in the lesson's example) but cuts database load by **10×**. Think of the cache as a load shield for the database, with latency as a bonus.

### Tail latency still sees the misses
p50 latency reflects hits; p99 often reflects misses. With a 95% hit ratio, 1 request in 20 pays the full database cost, so your p99 is the database's latency, not the cache's. If p99 matters, look at what the misses cost, not only how many there are.

### Hit ratio is not stable
It drops after deploys that change key formats, after cache node restarts, when a new feature reads keys nobody has cached yet, and when traffic shifts (a sale on items in the long tail). Track the hit ratio as a metric and alert on sudden drops; it's an early warning for a database overload.

### Gotcha: the cache hides capacity debt
If the database can only survive at a 90% hit ratio, the cache is now a hard dependency, not an optimisation. A cache outage becomes a database outage. Write that dependency down, and decide whether the database should be able to survive a cold cache (more capacity) or whether you accept a degraded mode (shed load, serve stale).

**Drill:** worksheet part 1 has 20,000 QPS and a database that tolerates 2,000 QPS. During a deploy, the hit ratio falls from **95%** to **80%** for ten minutes. (a) What is the database QPS before and during the deploy? (b) What is the average latency during the deploy (cache 1 ms, DB 15 ms)? (c) Name two changes to the deploy process that keep the database under 2,000 QPS.

<details>
<summary>Check</summary>

- (a) Before: 20,000 × 5% = **1,000 QPS**. During: 20,000 × 20% = **4,000 QPS**, twice the DB's limit.
- (b) 0.8 × 1 + 0.2 × 16 = 0.8 + 3.2 = **4 ms** average. Latency looks fine; the database is the problem.
- (c) Any two of: roll out to a small share of instances at a time; keep reading old cache keys during rollout (tolerant reader); pre-warm the new key version before switching; rate-limit cache-miss reloads; add DB read replicas for the window.

</details>

---

## 3. Caching patterns

### Cache-aside in code
```python
def get_product(product_id):
    key = f"product:v1:{product_id}"
    cached = r.get(key)
    if cached is not None:
        return deserialize(cached)
    product = db.fetch_product(product_id)        # miss: go to the source of truth
    r.set(key, serialize(product), ex=3600)       # TTL as a safety net
    return product

def update_product(product_id, fields):
    db.update_product(product_id, fields)         # commit first
    r.delete(f"product:v1:{product_id}")          # then invalidate
```

The application owns both paths. The cache can be lost at any time without losing data, which is why this is the default.

### Comparing the patterns

| | Who writes the cache | Write latency | Risk |
|---|---|---|---|
| Cache-aside | app, on read miss | DB only | stale until delete or TTL; race on concurrent reads/writes (section 4) |
| Read-through | cache library, on miss | DB only | same as cache-aside, logic hidden in a library |
| Write-through | app or library, on every write | DB + cache | caches cold data; cache and DB can still diverge if one write fails |
| Write-behind | app writes cache; flusher writes DB later | cache only | data loss on cache failure; DB is behind by design |
| Refresh-ahead | background job reloads before expiry | n/a | wasted work on keys nobody reads again |

### Write-behind for counters
For hot counters, increment in Redis and flush deltas periodically:

```python
r.incrby(f"likes:delta:{post_id}", 1)             # per like: ~1 ms, no DB write

# flusher, every few seconds, per dirty post:
delta = r.getdel(f"likes:delta:{post_id}")        # GETDEL needs Redis 6.2+
if delta:
    db.execute("UPDATE posts SET likes = likes + %s WHERE id = %s", (int(delta), post_id))
```

`GETDEL` reads and clears atomically, so increments that arrive after it start a fresh delta. Two caveats: if the flusher crashes after `GETDEL` but before the `UPDATE` commits, that delta is lost; and if Redis loses data, so are all unflushed deltas. For likes that is fine. For money it is not.

### Gotcha: write-through is not a transaction
Writing to the DB and then the cache is two operations. If the cache write fails, or two writers interleave, the cache holds a value the DB does not. Write-through still needs a TTL or delete-on-write as a safety net.

**Drill:** worksheet item (d): a viral post gets **5,000 likes/s**. Using the write-behind sketch, the flusher runs every **5 s**. (a) How many DB writes per second does this post cause, compared with writing every like? (b) What is the maximum number of likes lost if Redis dies without persistence? (c) How should the UI show the count, and where does it read it from?

<details>
<summary>Check</summary>

- (a) One `UPDATE` per 5 s = **0.2 writes/s** for this post, versus 5,000/s. That's 25,000× fewer, and no lock contention on one row.
- (b) Up to one flush interval: 5,000 × 5 = **~25,000 likes** (more if the flusher was also behind). Acceptable for likes; state it explicitly.
- (c) Displayed count = DB value + current Redis delta, rounded ("12.3K"). Reading only the DB would lag by up to 5 s, which is also acceptable. Any answer that names the source and accepts approximation is fine.

</details>

---

## 4. Invalidation

### Why delete beats set: the timeline
Two writers update the same product, and each then writes its new value into the cache:

```
t1  writer A: DB price = 10
t2  writer B: DB price = 12          (B commits last: DB says 12)
t3  writer B: cache price = 12
t4  writer A: cache price = 10       (A was slow)  → cache says 10 until TTL
```

With delete-on-write, both writers just delete the key. The next reader loads 12 from the DB.

### Delete is not perfect either
Cache-aside has a rarer race between a reader and a writer:

```
t1  reader: cache miss, reads DB price = 10
t2  writer: DB price = 12, deletes cache key (nothing there yet)
t3  reader: sets cache price = 10    → stale until TTL
```

It needs a slow reader to land exactly in that window, so it is rare, but at scale rare things happen daily. Mitigations:
- **A TTL always**, so staleness is bounded.
- **Leases** (from Facebook's memcache paper): on a miss the cache hands out a token, and a later delete invalidates it, so the slow reader's `set` is rejected.
- **Version checks**: store a version with the value and only overwrite an older version.
- **Delayed second delete**: delete again a short time after the write. Cheap and crude.

### Event-driven invalidation
Instead of every code path remembering to delete, publish change events from the database (change data capture, or the outbox from lesson 005) and have one consumer delete or refresh affected keys. It catches writes from scripts and other services that would otherwise bypass invalidation. The cost is a small delay and another moving part.

### Versioned keys
Putting a schema version in the key (`product:v2:{id}`) makes format changes safe: new code never reads old entries, and old entries simply expire. During a rolling deploy both versions are cached side by side, so plan for roughly double memory for those keys for one TTL.

**Drill:** worksheet part 3 crashed for an hour because of a cached format change. Design the fix as a short runbook: (a) the key naming scheme, (b) what happens on a cache miss for `v2` while `v1` entries still exist, (c) the extra memory needed if the hot set is 500 MB and the TTL is 1 hour, and for how long, (d) how you would roll back.

<details>
<summary>Check</summary>

- (a) `product:v2:{id}`; the version is a constant in code, bumped with any change to the serialised shape.
- (b) Load from the DB and write `v2`. Optionally read `v1` and convert, if DB load is a concern (ties back to section 2).
- (c) Up to **~500 MB extra** (both versions of the hot set) for up to **one TTL (1 hour)** after the last old instance stops writing `v1`.
- (d) Rolling back to `v1` code works immediately because `v1` keys were never overwritten; they may be stale by up to one TTL, which is acceptable for a catalog. Mentioning that rollback must not read `v2` is a plus.

</details>

---

## 5. Classic failure modes

### Stampede (thundering herd)
A hot key expires and every concurrent request misses at once. Fixes, from simplest:

| Fix | How | Trade-off |
|---|---|---|
| Request coalescing (single-flight) | within one process, the first miss reloads; others wait for its result | limits DB load to one reload per process, not per cluster |
| Distributed lock | `SET lock:key token NX PX 5000`; winner reloads, losers wait or serve stale | lock holder can die; always set an expiry |
| Serve stale while refreshing | keep the old value past its soft expiry; one request refreshes in the background | readers briefly see old data |
| Probabilistic early refresh | each reader refreshes early with a probability that rises near expiry | no coordination; some duplicate work |
| TTL jitter | `ttl = 3600 + random(0, 300)` | prevents many keys expiring together |

### Penetration
Requests for IDs that don't exist always miss and always hit the DB. Attackers can do this on purpose. Cache the "not found" result with a short TTL, validate IDs before lookup, or put a Bloom filter of existing IDs in front.

### Hot keys
Even with a perfect hit ratio, one key on one cache shard can exceed that node's capacity (a celebrity's profile, the scoreboard). Fixes: a small **in-process cache** with a TTL of a second or two in each app server, or replicating the key under several names (`score:1`, `score:2`, ...) and reading a random copy.

### Avalanche and cold start
Many keys expiring at once (all set by the same warm-up job with the same TTL), or a cache node restarting empty, sends a wave of misses to the DB. Jitter TTLs, warm caches before taking traffic, and restore capacity gradually.

**Drill:** worksheet item (c): **1M viewers** poll the scoreboard every **2 s** through **50 app servers**. The cached value has a 2 s TTL; reloading it from the DB takes **20 ms**. (a) What is the request rate? (b) Without any protection, roughly how many DB queries fire during the 20 ms reload window after each expiry? (c) With single-flight in each app server, what is the maximum? (d) With a 1 s in-process cache in each app server in front of Redis, how many requests per second reach Redis for this key?

<details>
<summary>Check</summary>

- (a) 1M / 2 s = **500,000 req/s**.
- (b) 500,000 × 0.02 s = **~10,000** queries per expiry, every 2 s. A self-inflicted spike.
- (c) One per app server: **50** per expiry.
- (d) Each server refreshes once per second: **~50 req/s** to Redis, instead of 500,000. Staleness grows by up to 1 s, which a scoreboard tolerates.

</details>

---

## 6. Cache layers and HTTP caching

### HTTP caching headers
Browsers and CDNs follow HTTP caching rules (RFC 9111). The headers you will use most:

```
Cache-Control: public, max-age=60, s-maxage=300, stale-while-revalidate=30
ETag: "a1b2c3"
```

| Directive | Meaning |
|---|---|
| `max-age=N` | any cache may reuse the response for N seconds |
| `s-maxage=N` | overrides `max-age` for shared caches (CDNs, proxies) |
| `private` | only the user's browser may store it (personalised pages) |
| `no-store` | nobody may store it (sensitive data) |
| `no-cache` | may store, but must revalidate before each reuse |
| `stale-while-revalidate=N` | may serve stale for N s while refreshing in the background (RFC 5861) |
| `ETag` + `If-None-Match` | revalidation: the server answers `304 Not Modified` with no body if unchanged |

### Staleness adds up across layers
Each layer has its own TTL. A browser can hold a copy it got from a CDN, which got it from your app, which got it from Redis. Deleting the Redis key does nothing about the CDN copy unless you also purge the CDN.

How much the TTLs add up depends on the `Age` header. A compliant shared cache sends `Age` (seconds the response has already spent in caches), and a downstream cache subtracts it from its own freshness lifetime, so worst-case staleness is closer to the *largest* TTL. If a layer drops or resets `Age`, the TTLs stack and the worst case is roughly their *sum*. Plan for the sum unless you have checked what your CDN sends.

### Choosing a layer
- **Browser**: zero server cost; you can't invalidate it, so keep `max-age` short for anything that changes, and use versioned URLs (`app.3f9c.js`) with long TTLs for static assets.
- **CDN**: absorbs most global traffic and cuts latency for distant users; supports purges, but purges take time to propagate.
- **In-process**: fastest (no network), but each instance has its own copy, so instances disagree briefly and memory is multiplied by instance count.
- **Shared cache (Redis/Memcached)**: one copy for all instances, explicit invalidation, ~0.5–1 ms per hop.

### Gotcha: personalised data at the CDN
A response containing one user's data, cached with `public`, can be served to other users. Mark personalised responses `private` or `no-store`, and be careful with CDN rules that ignore cookies or the `Authorization` header in the cache key.

**Drill:** the catalog page (worksheet item a) is served with `Cache-Control: public, max-age=60, s-maxage=300`, and Redis holds products with a 1-hour TTL plus delete-on-write. An admin fixes a wrong price. (a) What is the worst-case time before every user sees the new price, without a CDN purge? (b) With a CDN purge as part of the admin save? (c) Which header change would you make for item (b), the bank balance page?

<details>
<summary>Check</summary>

- (a) Redis is deleted on write, so it doesn't add staleness. The CDN can hold a copy for up to 300 s. If the CDN sends `Age`, a browser that fetched that old copy treats it as already expired, so the worst case is **~5 minutes**. If `Age` is missing, the browser keeps it 60 s more: **~6 minutes**. Either answer with the reasoning is fine.
- (b) Purge time (seconds) plus browser `max-age`: **~1 minute**.
- (c) `Cache-Control: private, no-store` (or at least `private, no-cache`). Never `public` for account data. Mentioning that the CDN must not cache it at all earns full marks.

</details>

---

## Further reading
- [Redis docs: Key eviction](https://redis.io/docs/latest/develop/reference/eviction/)
- [MDN: HTTP caching](https://developer.mozilla.org/en-US/docs/Web/HTTP/Caching)
- [RFC 9111: HTTP Caching](https://www.rfc-editor.org/rfc/rfc9111)
- [RFC 5861: HTTP Cache-Control extensions for stale content](https://www.rfc-editor.org/rfc/rfc5861)
- [Nishtala et al.: Scaling Memcache at Facebook (NSDI 2013)](https://www.usenix.org/system/files/conference/nsdi13/nsdi13-final170_update.pdf)
- [AWS: Caching best practices](https://aws.amazon.com/caching/best-practices/)

Back to [the lesson](README.md).
