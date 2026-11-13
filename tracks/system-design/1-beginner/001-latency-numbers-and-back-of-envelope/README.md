# 001 · Latency numbers and back-of-envelope estimates

> Track: `system-design` · Level: beginner · Time: ~25 min

## Why it matters (2 min)
Every design discussion starts with "how big is this?" Ten requests per second and 100,000 per second need completely different systems. Engineers who can estimate load, storage and latency in two minutes on a whiteboard kill bad designs early and choose the boring solution when it's enough. It's pure judgment, and it's what senior design reviews are made of.

## Core concepts (8–10 min)

**Latency numbers to remember** (orders of magnitude are what matter):

| Operation | Time | Relative |
|---|---|---|
| L1 cache / RAM reference | ~1 ns / ~100 ns | |
| Read 1 MB sequentially from memory | ~10 µs | |
| Redis GET in the same data center | ~0.5 ms | |
| SSD random read | ~0.1 ms | |
| Simple indexed DB query (same DC) | ~1 ms | |
| Read 1 MB from SSD | ~1 ms | |
| Round trip within a region (AZ to AZ) | ~1 ms | |
| Round trip across a continent | ~40 ms | |
| Round trip US ↔ Europe | ~80 ms | |
| LLM response (a few hundred tokens) | 1–10 s | |

Takeaways: memory ≫ SSD ≫ network; **round trips across regions dominate everything**; an LLM call is roughly 1,000 database queries in wall-clock time.

**Handy conversions:**
- 1 day ≈ **100,000 seconds** (86,400, but round for mental math)
- 1M requests/day ≈ **12 requests/second** average
- Peak traffic ≈ **2–3× average** (more for spiky consumer apps)
- 1 KB × 1M = 1 GB; 1 MB × 1M = 1 TB

**Back-of-envelope method:**
1. Write down assumptions (users, actions per user, object size).
2. Compute requests/day, then average and peak QPS.
3. Compute storage per day, then per year (× replication factor).
4. Compute bandwidth (QPS × response size).
5. Sanity-check: one Postgres box does thousands of simple QPS; one app server does hundreds to thousands; a CDN exists for a reason.

Precision doesn't matter. Being within 2–5× is plenty to choose an architecture.

## Hands-on (10–15 min)
Fill in `exercise/worksheet.md` with pen-and-paper math (no calculator for the first pass), then compare with `solution/worksheet.md`.

## Check yourself
1. Roughly how many requests per second is 50M requests a day?
2. A page makes 20 sequential DB calls to a database in another region (80 ms round trip). What's the page latency, and what's the fix?
3. Why estimate *peak* QPS, not just average?

<details>
<summary>Answers</summary>

1. ~600 QPS average (50M / 86,400 ≈ 580); plan for ~1,500 at peak.
2. 20 × 80 ms = 1.6 s. Fixes: move the app next to the DB, batch into one query, run the calls in parallel, or cache. Mostly, *stop crossing regions in a loop*.
3. Systems fail at peak, not on average. Capacity, autoscaling and rate limits are all sized for peak.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (latency numbers, handy conversions, the back-of-envelope method, sanity checks), each with a drill
- [Latency numbers every programmer should know (interactive)](https://colin-scott.github.io/personal_website/research/interactive_latency.html)

## Next
→ [002 · Caching strategies](../002-caching-strategies/)
