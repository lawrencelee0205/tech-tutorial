# Worksheet: design a URL shortener (solution)

One reasonable design. Yours can differ; check that you covered the same decisions and named what you gave up.

## 1. Requirements
Functional:
- Create a short URL for a long URL (optionally with a custom alias and an expiry)
- Redirect a short URL to its long URL
- Owners can see click counts and disable their links

Out of scope: user accounts/billing beyond an owner ID, link editing UI, QR codes, detailed geo analytics.

Non-functional:
- **Redirect latency:** p99 < 50 ms server-side (it's on the critical path of someone else's click)
- **Availability of redirects: very high** (99.99%). A dead redirect breaks links printed on posters and in emails forever. Creation can be less available (99.9%).
- **Consistency:** a new link should work within a second or two of creation; eventual consistency is fine for click counts
- **Durability:** never lose a mapping; a lost mapping is a permanently broken link

## 2. Estimates
- Writes: 100M / 2.6M s ≈ **40/s** average, **~120/s** peak. Tiny.
- Redirects: 100 × 100M = 10B/month → 10B / 2.6M ≈ **3,850/s** average, **~11,500/s** peak
- Storage: 100M × 12 × 5 = **6B records** × 500 B = **3 TB** (≈ 9 TB with 3 replicas). Fits a single well-provisioned database, but growing; a horizontally scalable KV store keeps options open.
- Code length: 6 chars give 56.8B codes, so 6B would already fill ~11%, and collisions and future growth argue for **7 chars (3.5T)**, which is ~0.17% full after 5 years
- Cache: 20M × 500 B = **10 GB** → fits in one Redis node (use a replicated pair). Click traffic is heavily skewed, so expect a 90%+ hit ratio.
- Bandwidth: 11,500/s × 500 B ≈ 5.75 MB/s ≈ **46 Mbps**. Negligible; not a design driver.

**Takeaway:** a read-heavy, small-data system. The design effort goes into the read path's latency and availability, not throughput.

## 3. API
```
POST /v1/urls
  Idempotency-Key: <uuid>                          (optional; safe client retries)
  { "long_url": "https://...", "custom_alias": "my-launch", "expires_at": "2027-01-01" }
  → 201 Created  { "code": "Ab3dE9x", "short_url": "https://sho.rt/Ab3dE9x" }
  → 409 Conflict if the alias is taken; 400/422 for an invalid or blocked URL

GET /{code}
  → 302 Found, Location: <long_url>, Cache-Control: private, max-age=0 (or a short max-age)
  → 404 if unknown or expired, 410 Gone if disabled for abuse

GET  /v1/urls/{code}/stats   → click counts (owner only)
DELETE /v1/urls/{code}       → disable (owner only)
```
**302 vs 301:** choose **302** (or 307). Every click reaches us, so we can count clicks, expire links and kill malicious ones. Trade-off: more traffic, and slightly slower redirects for repeat visitors. 301 would be right only for a pure "vanity URL" product with no analytics.

## 4. Data model
```
urls:        code (PK) | long_url | owner_id | created_at | expires_at | status (active/disabled)
click_stats: code (PK) | day | count            (aggregated, written by the analytics pipeline)
```
Access pattern is a **single-key lookup by code**, no joins, no range scans. A key-value / wide-column store (DynamoDB, Cassandra) fits naturally and shards by `code` with no hot spots (random codes spread evenly). Postgres also works at 3 TB with a primary key on `code` and replicas for reads; choose it if the team knows it well, and plan for partitioning later. Both are defensible; say why you picked one.

## 5. High-level architecture
```
 CREATE                                            REDIRECT
 client                                            browser
   │ POST /v1/urls                                   │ GET /Ab3dE9x
   ▼                                                 ▼
 [ LB ] ──▶ [ API service ]                        [ LB ] ──▶ [ redirect service ] ──▶ [ Redis cache ]
               │  1. validate + safe-browsing check                │         (miss)          │
               │  2. generate code                                 │  ◀─────────────────────┘
               │  3. conditional insert                            │  ──miss──▶ [ KV store / DB ]
               ▼                                                   │
        [ KV store / DB ] (replicated)                             │ click event (async, fire-and-forget)
                                                                   ▼
                                               [ Kafka ] ──▶ [ aggregator ] ──▶ click_stats
```
Redirect service is stateless and horizontally scaled (lesson 004). The click event is async so analytics can never slow down or break a redirect.

## 6. Deep dives
**a) Generating codes**

| Approach | Pros | Cons |
|---|---|---|
| Hash (MD5/SHA) of long URL, take 7 base62 chars | Same URL → same code (dedupe) | Collisions must be detected and resolved (append salt, rehash); dedupe is often *unwanted* (different owners want separate stats) |
| Counter + base62 | No collisions, short codes | Needs a coordinated counter (hand out ranges of 1,000 IDs per server to avoid a bottleneck); **enumerable** unless scrambled |
| **Random 7 chars + insert-if-absent** | No coordination, stateless servers, not sequential | Retry on collision: at 6B used of 3.5T, ~0.17% of inserts retry once. Fine. |
| Pre-generated key pool | Fast, no collisions at write time | Another service and DB to run; keys handed out but unused are lost |

**Pick random + conditional insert** (`INSERT ... ON CONFLICT DO NOTHING`, or a DynamoDB condition expression). At ~120 writes/s, simplicity wins. Note that short codes are **not secrets**: with 6B of 3.5T codes in use, about 1 in 590 random guesses hits a real link, so rate-limit redirects per IP and tell users not to shorten private documents.

**b) Custom aliases:** share the same namespace, so check-and-insert atomically (same conditional insert → `409` if taken). Reserve words (`api`, `admin`, `login`), block offensive/brand-impersonating aliases, and rate-limit creation so squatters can't grab every dictionary word.

**c) Click analytics:** the redirect service emits an event (code, timestamp, referrer, country) to a buffer/Kafka and returns immediately; aggregators batch counts per code per day. Volume: 10B events/month × ~100 B ≈ 1 TB/month raw. Keep raw events for a short window, aggregates long-term. Counts are eventually consistent (seconds to minutes), which is fine. Never `UPDATE count = count + 1` in the redirect path: a viral link would serialize on one row (lesson 002, the likes counter).

**d) Abuse:** check URLs at creation against a safe-browsing list; re-scan periodically (destinations change after creation); a `disabled` status that the redirect path respects (another reason for 302 and short cache TTLs); report-abuse endpoint; rate-limit creation per account/IP (lesson 007); an interstitial warning page for suspicious links.

## 7. Bottlenecks and trade-offs
- **First to hurt:** cache misses on a cold or restarted Redis (11,500/s peak onto the DB). Mitigate with a replicated cache, warm-up, and a DB tier sized for a degraded hit ratio.
- **Hot links:** one viral code is a single hot key. Redis handles ~100k reads/s per key, but add a small in-process cache (1–5 s TTL) in the redirect service so a hot link doesn't even reach Redis.
- **Trade-offs made:** 302 (analytics, control) over 301 (less traffic); random codes (simplicity) over guaranteed-short counter codes; eventual consistency for stats; an extra cache layer that can serve a disabled link for up to its TTL.

## 8. What changes at 10×
1B URLs/month (~385 writes/s avg, ~1,150 peak) and 100B redirects/month (~38,500/s avg, **~115,000/s** peak); 60B records ≈ 30 TB over 5 years.
- **Storage:** past comfortable single-primary size → a horizontally sharded KV store, partitioned by `code` (hash; even spread, lesson 008)
- **Redirects:** cache at the **edge/CDN** with a short TTL (e.g. 60 s), accepting that disabling a link takes up to a minute. Multi-region deployment with local read replicas, since a redirect from Sydney shouldn't cross an ocean.
- **Codes:** 7 chars still fine (60B / 3.5T ≈ 1.7% full; ~1.7% of inserts retry once)
- **Analytics:** ~10 TB/month raw events; sample or pre-aggregate at the edge, stream into a columnar store
- **Organizational:** abuse handling becomes a team, not a feature
