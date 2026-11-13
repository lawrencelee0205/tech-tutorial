# 010 · Deep dive: Design a news feed

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small design or estimation task that extends `exercise/worksheet.md`. Write your answer on paper or under a "Drills" heading in your copy of the worksheet, then check it against the criteria given with the drill (expected numbers are included where there is one right answer).

All latency and throughput figures below are approximate, order-of-magnitude values. Where a drill needs a capacity number the worksheet doesn't give, the drill states it.

Contents:
1. [Fan-out on write](#1-fan-out-on-write)
2. [Fan-out on read](#2-fan-out-on-read)
3. [The celebrity problem and the hybrid](#3-the-celebrity-problem-and-the-hybrid)
4. [Feed storage: IDs, hydration and cursors](#4-feed-storage-ids-hydration-and-cursors)
5. [Ranked feeds](#5-ranked-feeds)

---

## 1. Fan-out on write

### The worker loop
A post is committed once, then an event drives the fan-out. A worker:
1. Reads the event (`post_id`, `author_id`, `created_at`).
2. Pages through the author's followers in batches (say 1,000 at a time) from the `followers` table sharded by `followee_id`.
3. Skips followers who are inactive, have muted the author, or are blocked.
4. Writes the post into each remaining follower's feed, **pipelined** to Redis so 1,000 writes cost a few round trips, not 1,000.
5. Commits its progress (the last follower page done), so a crash resumes instead of restarting.

Per follower, the Redis work is "add, then trim to the cap":

```
ZADD feed:{follower_id} <created_at_ms> <post_id>
ZREMRANGEBYRANK feed:{follower_id} 0 -201      # keep only the newest 200
```

### Make it idempotent
Workers crash and events get redelivered, so fan-out runs at least once per follower. `ZADD` of the same member and score is a no-op, so redelivery is harmless. Avoid designs where a retry appends a duplicate (for example `LPUSH` to a list without a dedupe check).

### Ordering and fairness
- Partition the post event stream by `author_id` so one author's posts fan out in order.
- Split big fan-outs into many small tasks (one per follower page) so a large account doesn't block a worker for minutes. Put tasks from huge accounts in a separate, lower-priority queue, so a normal user's post doesn't wait behind 50M inserts.

### Costs that hide in "just push"
- **Unfollow and block** must undo pushed entries, or the read path must filter them (cheaper; see section 4).
- **Follow** needs a backfill of the followee's recent posts.
- **Feeds of inactive users** are written and never read. Skipping users inactive for 30 days usually removes a large share of the writes; rebuild their feed by pull when they return.

**Drill:** rework the push estimate from worksheet section 2 with the inactive-user rule. Assume only **40%** of follow edges point to followers active in the last 30 days. (a) How many feed inserts per second does pure push need, average and peak? (b) Each insert is two Redis commands (`ZADD` + trim). If one Redis node handles about **150,000 commands/s** with pipelining (given), how many nodes does the write load alone need at peak? (c) What does a returning inactive user experience, and what bounds its cost?
*Check:* (a) 20B × 0.4 / 86,400 ≈ **93,000/s** average, **~280,000/s** peak. (b) 280,000 × 2 / 150,000 ≈ 3.7, so **at least 4 nodes** before reads, replicas and headroom (in practice the memory size, not this write rate, sets the node count). (c) A slower first load while the feed is rebuilt by pull (~200 followee lookups), bounded by fetching only each followee's last few posts.

---

## 2. Fan-out on read

### The merge
Each author has a timeline of recent post IDs (newest first). Reading a feed is a k-way merge of the followees' timelines:

```python
import heapq, itertools

def pull_feed(followee_timelines, limit=20):
    """Each timeline is a list of (created_at_ms, post_id), newest first."""
    merged = heapq.merge(*followee_timelines, key=lambda e: e[0], reverse=True)
    return list(itertools.islice(merged, limit))
```

The merge is cheap in CPU: about *total entries × log₂(k)* comparisons for *k* timelines, and with early stopping only the first `limit` entries are consumed. The expensive part is **fetching** k timelines, which are spread over many cache shards.

### Making pull affordable
- **Bound the fetch:** read only the last few posts per followee (since the reader only wants 20).
- **Batch by shard:** group the k author IDs by cache shard and send one multi-get per shard, in parallel. Latency becomes the slowest shard's latency, so tail latency matters (lesson 008, section 6).
- **Cache author timelines**, especially for popular authors: they're read by many feeds and change only when that author posts.
- **Cache the merged result** for a short time per user (a minute), so pull-to-refresh twice doesn't redo the merge.

### Where pull wins
- Users who follow thousands of accounts but rarely read (push would write a lot for nothing).
- Freshness-critical views (no fan-out delay).
- Rare or rebuilt reads, such as a user returning after months.
- Write-heavy authors (the celebrity case, section 3).

**Drill:** a returning inactive user's feed is rebuilt by pull. They follow **200** accounts, and you fetch the newest **20** post IDs from each. Author timelines live on **50** cache shards, each answering a batched multi-get in about **2 ms** (given), all in parallel. (a) How many IDs are fetched, and roughly how many comparisons does the merge need? (b) What is the fetch latency in the best case, and what sets the worst case? (c) Why fetch 20 per followee and not 200?
*Check:* (a) 200 × 20 = **4,000 IDs**; about 4,000 × log₂(200) ≈ **30,000 comparisons**: negligible CPU. (b) About **2 ms** best case (one parallel round), set in the worst case by the slowest of up to 50 shards. (c) The first page only needs 20 entries; each followee can contribute at most 20 of them. Fetching more only helps deeper pages, which you can fetch later.

---

## 3. The celebrity problem and the hybrid

### Why the averages lie
The worksheet's "average 200 followers" hides a power law: most accounts have few followers, a handful have tens of millions, and those few accounts generate a large share of all fan-out. Always ask for the distribution, not just the mean.

### Running the hybrid
- **Threshold by follower count** (e.g. 100k). Accounts above it are "pulled": their posts go only into their own author timeline.
- **At read time**, the feed service reads the precomputed feed plus the recent posts of the followed pulled accounts (usually a handful), and merges them.
- **Crossing the threshold** is an event, not a constant: an account that grows past it stops being pushed. Its older posts are already in feeds, so the merge must **dedupe by post ID**. Use some hysteresis (switch up at 100k, back down at 80k) so accounts near the line don't flip daily.
- **Per-account overrides**: the threshold can also consider posting frequency. An account with 50k followers that posts 200 times a day costs more than one with 500k that posts weekly.

### What the hybrid costs on reads
Each read adds one batched lookup for the pulled accounts the user follows. Those timelines are few and extremely popular, so they sit in an in-process cache with a few seconds' TTL in each feed server. The cost is a bit of read-path complexity and a few ms, in exchange for removing the biggest write storms.

### Tuning the threshold
Lower threshold: fewer writes, more read-time merging. Higher threshold: the reverse. Measure both sides (fan-out queue delay and feed p99) and move the threshold until neither dominates. It's a knob, not a law.

**Drill:** suppose **1,000** accounts are above the 100k threshold, with an average of **1M** followers each, and each posts **2** times/day. (a) How many feed inserts per day would pure push spend on them, and what share of the worksheet's 20B/day is that? (b) If the average reader follows **10** pulled accounts, how many extra timeline lookups per second does the hybrid add at the average 35,000 feed reads/s? (c) Why are those lookups cheap despite the large number?
*Check:* (a) 1,000 × 2 × 1M = **2B inserts/day**, **10%** of 20B. (b) 35,000 × 10 = **350,000 lookups/s**, done as one batched multi-get per feed read. (c) They hit only ~1,000 distinct keys, which fit in every feed server's in-process cache; most never reach Redis. Your answer should mention deduplication when an account crosses the threshold.

---

## 4. Feed storage: IDs, hydration and cursors

### IDs, then hydrate
A feed entry is an ID and a timestamp (~16 bytes). Hydration turns a page of 20 IDs into a response:
1. Multi-get the 20 posts from the post cache (misses go to the posts DB, batched).
2. Collect the distinct author IDs and multi-get authors.
3. Multi-get counters (likes, replies) and the viewer's own state ("did I like this?").
4. Drop deleted, hidden or blocked items, then fetch a few extra IDs if the page came up short.

That's three or four batched calls per page, never one call per post. Storing full posts in feeds would cost ~1 KB × 200 × 300M ≈ 60 TB instead of ~1 TB, and every edit or delete would have to touch millions of copies.

### Snowflake-style IDs
A common layout for 64-bit time-sortable IDs:

| Bits | Field | Gives you |
|---|---|---|
| 1 | Sign, always 0 | Positive in signed 64-bit types |
| 41 | Milliseconds since a custom epoch | ~69 years of IDs |
| 10 | Machine/worker ID | 1,024 generators |
| 12 | Sequence within the millisecond | 4,096 IDs/ms per generator |

Sorting by ID is sorting by creation time (to the millisecond, across machines with synchronized clocks). Gotchas:
- **Clock going backwards** (NTP correction) can create duplicate or out-of-order IDs; generators must wait or refuse until the clock catches up.
- **JavaScript numbers** are doubles and represent integers exactly only up to 2^53. A 64-bit ID loses precision in a browser, which is why APIs often return IDs as strings as well.

### The Redis score trap
Redis sorted-set scores are also doubles. Using a 64-bit Snowflake ID as the score silently rounds it, so different posts get the same score. Use the millisecond timestamp (which fits easily below 2^53) as the score and the ID as the member. Members with equal scores are ordered lexicographically.

### Cursor pagination
Encode the last item's `(score, post_id)` in an opaque cursor (e.g. base64 of JSON). The next page asks for entries at or below that score and skips entries already returned:

```
# Redis 6.2+: newest first, scores <= 1731500000000, at most 25 entries
ZRANGE feed:42 1731500000000 -inf BYSCORE REV LIMIT 0 25
```

Fetching slightly more than the page size and skipping the IDs at the cursor handles several posts with the same millisecond. Offsets (`?page=3`) break because new posts arrive at the top while the user scrolls, shifting every item down.

**Drill:** (a) Using the Snowflake layout above with a custom epoch of 1 January 2026, in roughly which year do the 41 timestamp bits run out? (b) The worksheet's peak is ~3,500 posts/s. How many generators would that need at minimum, and how much headroom does one generator have? (c) Write the cursor for a page whose last item has score `1731500000000` and post ID `7262012345678901234`, as a JSON object before encoding, and explain why the ID must be a string in it.
*Check:* (a) 2^41 ms ≈ 69.7 years, so around **2095**. (b) **One**: a generator can issue 4,096 IDs/ms ≈ **4 million/s**, over 1,000× the peak; you run several for availability, not throughput. (c) Something like `{"s": 1731500000000, "id": "7262012345678901234"}`; the ID exceeds 2^53, so a JSON number would lose precision in JavaScript clients.

---

## 5. Ranked feeds

### Two stages
1. **Candidate generation**: gather a few hundred to a few thousand candidates from cheap sources: the precomputed feed, pulled accounts, plus extra sources (popular posts in your network, recommended accounts).
2. **Ranking**: a model scores each candidate using features (author affinity, post age, engagement so far, media type), and the top results become the page. Large systems often add a light first-pass ranker to cut thousands of candidates to hundreds before the expensive model.

The push/pull machinery doesn't go away; it becomes candidate generation.

### New problems ranking brings
- **Pagination.** Scores change between requests, so page 2 can repeat or skip items. Snapshot the ranked list per session (store the ordered IDs for a few minutes) and paginate over the snapshot.
- **Cost.** Every feed load runs the model on hundreds of candidates. Cache ranked pages briefly and rank incrementally (only new candidates since the last load).
- **Feature freshness.** Engagement counts change by the second; features come from a feature store that is seconds to minutes behind. That's acceptable, but design for it.
- **Feedback loops and integrity.** Ranking amplifies whatever it rewards. Product, policy and integrity teams decide what the objective should be; engineering makes it measurable.
- **Explainability.** "Why am I seeing this?" requires logging the features and scores behind each page.

### Measure, then ship
Ranking changes are evaluated with offline metrics on logged data and then online A/B tests on engagement and long-term retention. A change that raises clicks today can lower retention in a month, so watch both.

**Drill:** worksheet section 8 adds ranking at 10× scale. Assume a peak of **100,000** feed loads/s, **500** candidates per load, and a ranking server that scores about **100,000** candidates/s (given). (a) How many ranking servers does peak need? (b) If **40%** of loads are served from a 5-minute per-user ranked snapshot, how many servers now? (c) Describe how page 2 is served from the snapshot and what happens when the snapshot expires mid-scroll.
*Check:* (a) 100,000 × 500 = 50M scores/s ÷ 100,000 = **500 servers**. (b) 50M × 0.6 / 100,000 = **300 servers**. (c) Page 2 reads the next IDs from the stored ordered list and hydrates them; on expiry, either extend the snapshot while the session is active or re-rank and filter out IDs already shown. Your answer should mention that cached snapshots trade freshness for cost.

---

## Further reading
- [InfoQ: Timelines at Scale (Raffi Krikorian, Twitter)](https://www.infoq.com/presentations/Twitter-Timeline-Scalability/)
- [Redis: sorted sets](https://redis.io/docs/latest/develop/data-types/sorted-sets/)
- [Redis: ZRANGE command](https://redis.io/docs/latest/commands/zrange/)
- [MDN: Number.MAX_SAFE_INTEGER](https://developer.mozilla.org/en-US/docs/Web/JavaScript/Reference/Global_Objects/Number/MAX_SAFE_INTEGER)
- Martin Kleppmann, *Designing Data-Intensive Applications*, chapter 1 (the Twitter home timeline example)

Back to [the lesson](README.md).
