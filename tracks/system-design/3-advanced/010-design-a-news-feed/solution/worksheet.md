# Worksheet: design a news feed (solution)

One reasonable design. Check that you reached a push/pull decision *from the numbers* and named what it costs.

## 1. Requirements
Functional:
- Create a post (text, optional images)
- Follow / unfollow users
- View the home feed: posts from followed accounts, newest first, paginated
- (Assumed) see your own posts in your feed

Out of scope: ranking (phase 2), comments, likes UI, notifications, search, ads, direct messages.

Non-functional:
- **Feed load p99 < 200 ms** server-side; it's the app's front page
- **Freshness:** a post shows up in followers' feeds within ~5–10 s typically; a minute for huge accounts is acceptable
- **Availability over consistency:** a slightly stale or incomplete feed beats an error page (lesson 006); but *your own* post must appear for you immediately (read-your-writes)
- **Durability:** posts must never be lost; feeds are a derived cache and can be rebuilt

## 2. Estimates
- Feed reads: 300M × 10 = 3B/day → **~35,000/s** average, **~100,000/s** peak
- Posts: 100M/day → **~1,200/s** average, **~3,500/s** peak
- Average followers = average followees = **200** (every follow edge is one "following" and one "follower")
- Pure push: 100M × 200 = 20B inserts/day → **~230,000/s** average, **~700,000/s** peak
- Pure pull: 35,000 × 200 = **~7M followee lookups/s** average (~21M at peak), plus merging 200 lists per request
- Celebrity post: **50M inserts** → 50 s of the *entire* fan-out fleet at 1M/s, while ~230k/s of normal fan-out queues up behind it. If that account posts 10×/day, it alone generates 500M inserts/day, **2.5%** of all fan-out, mostly to followers who won't open the app that day.
- Feed cache: 200 × 16 B = 3.2 KB per user × 300M ≈ **~1 TB raw** (maybe 2–3 TB with Redis overhead, and double it for replicas). A Redis cluster of a few dozen nodes. Large, but normal.
- Posts: 100M × 1 KB = 100 GB/day → **~36.5 TB/year**: a sharded database

**Takeaway:** pure pull costs ~7M lookups/s on a 100k/s read path; pure push costs ~700k inserts/s at peak and breaks on celebrities. Reads outnumber posts 30:1 (3B vs 100M), so precomputing (push) pays off for normal accounts.

## 3. API
```
POST   /v1/posts                 { "text": "...", "media_ids": [...] }  → 201 { "post_id": ... }
DELETE /v1/posts/{post_id}                                              → 204
PUT    /v1/users/{id}/followers/me     (follow; idempotent)             → 204
DELETE /v1/users/{id}/followers/me     (unfollow)                       → 204
GET    /v1/feed?limit=20&cursor=<opaque>
  → 200 { "posts": [ {post, author, counts}... ], "next_cursor": "..." }
```
Follow as `PUT` makes retries harmless (lesson 003). The cursor encodes the last post ID seen.

## 4. Data model
```
posts       post_id (Snowflake, time-sortable) | author_id | text | media_keys | created_at | deleted
            → sharded by author_id: "an author's recent posts" is one shard (needed for pull and backfill)

followers   (followee_id, follower_id)   → sharded by followee_id: "who do I fan out to?"
following   (follower_id, followee_id)   → sharded by follower_id: "whom do I follow?" (the read merge)
            the same edges stored twice, one per access pattern (lesson 008)

feed:{user_id}  Redis sorted set of post_id scored by time, capped at 200 entries
                → partitioned by user_id; it's a cache, rebuildable from posts + following
```
Posts in a sharded SQL or wide-column store (Cassandra/ScyllaDB) with a cache for hot posts; the graph in a sharded SQL store; feeds in Redis.

## 5. High-level architecture
```
 WRITE PATH
 client ─POST─▶ [LB] ─▶ [post service] ─▶ posts DB  (+ outbox event, lesson 005)
                                │
                                ▼
                         [ Kafka: new-posts ]  (partitioned by author_id)
                                │
                                ▼
                        [ fan-out workers ] ─ page through followers (1k at a time) ─▶ [ feed cache (Redis) ]
                          • skip if author is a "celebrity" (pull instead)
                          • skip followers inactive > 30 days

 READ PATH
 client ─GET /feed─▶ [LB] ─▶ [feed service]
                                │ 1. ZREVRANGE feed:{user} (precomputed IDs)
                                │ 2. recent post IDs of followed celebrities ◀── [ hot-post cache ]
                                │ 3. merge by time, apply cursor, take 20
                                │ 4. hydrate: multi-get posts, authors, counts ◀── [ post cache ] ─miss─▶ posts DB
                                │ 5. drop deleted / blocked / hidden
                                ▼
                             response
```

## 6. Deep dives
**a) Hybrid fan-out.** Push for accounts below a threshold (say **100k followers**), pull for those above. Why:
- Push keeps the common read to ~1 Redis call, which we need at 100k reads/s.
- Celebrities are few (thousands of accounts), and their recent posts are a small, extremely hot set that caches perfectly, so pulling them is cheap: a user follows maybe ~10 of them, which adds ~10 cache lookups, one batched multi-get.
- Picking the threshold is a tuning knob: lower → less write amplification, more read-time merging. Measure both; it's not a constant.
- Alternative considered: pure pull with heavy caching (simpler writes, but 7M+ lookups/s and a high, variable p99). Another: pure push with a dedicated slow lane for celebrities (simpler reads, but minutes-late celebrity posts and wasted writes). Hybrid trades code complexity for both latency and cost.

**b) Read path.** Steps 1–5 above. Latency: ~1 ms Redis + ~2 ms celebrity multi-get + ~5–10 ms hydration (batched, never N+1, lesson 001) → **tens of ms**, comfortably under 200 ms. Paginate with a cursor = last `post_id`: the next page is "IDs < cursor". Beyond the 200 cached entries, fall back to pull (rare: few people scroll that far).

**c) Edge cases.**
- *Own post:* the post service writes it into the author's own feed synchronously (or the client inserts it locally). Read-your-writes where users notice it; eventual elsewhere.
- *New follow:* asynchronously backfill the followee's last ~20 posts into the follower's feed; until then, the merge simply doesn't include them. *Unfollow:* filter at read time with the current `following` set, clean up lazily.
- *Delete:* mark `deleted` on the post; hydration drops it from every feed instantly. No 2M-key cleanup on the hot path.
- *Returning inactive user:* their feed was never filled (we skipped them) or was evicted. Rebuild with pull on the first request (one slow-ish load, ~200 lookups, cached afterwards). That's the trade for not pushing into millions of dormant feeds.

## 7. Bottlenecks and trade-offs
- **Fan-out throughput** at peak (~700k/s, minus celebrity and inactive savings): scale workers and Redis shards; partitioning Kafka by author keeps one author's posts ordered.
- **Hot keys:** a celebrity's new post is read millions of times in minutes. Replicate hot keys, use an in-process cache with a few seconds' TTL in the feed service.
- **Redis memory (~TBs):** cap feed length, only keep feeds for active users, store IDs only.
- **Trade-offs made:** eventual consistency (seconds) for others' posts; two copies of the follow graph; hybrid complexity for predictable read latency; occasional slow first load for returning users.

## 8. What changes at 10×
10× posts with the same graph: 1B posts × 200 = 200B inserts/day → ~2.3M/s average, **~7M/s peak**. 10× feed opens: 30B/day → ~350k/s average, **~1M/s peak**.
- **Lower the celebrity threshold** (e.g. 10k followers) to shift work from writes to reads, and be stricter about pushing only to recently active users. These two levers remove most of the write amplification.
- **Regional deployment:** feed caches per region near users; posts replicated across regions asynchronously (a few seconds' delay is acceptable).
- **Ranked feed:** the precomputed list becomes a *candidate set* (e.g. 500 IDs), and a ranking service scores candidates per request with features (affinity, recency, engagement). Ranking adds tens of ms and GPU/CPU cost per feed load, so cache ranked pages for a few minutes per user and rank incrementally. Ranking also hurts cursor pagination (order changes between pages): snapshot the ranked list per session.
- **Storage:** ~365 TB/year of post metadata → tiered storage, old posts in cheaper storage.
