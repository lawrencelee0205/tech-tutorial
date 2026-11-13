# 001 · Deep dive: Latency numbers and back-of-envelope estimates

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a short pen-and-paper extension of `exercise/worksheet.md` (the photo-sharing app). Each drill has a **Check** block with the expected answers and criteria. Answers within 2–5× are fine if your reasoning matches.

All numbers in this file are **approximate orders of magnitude** for typical 2020s hardware and clouds. Real values vary with hardware, load and configuration; measure before you commit money.

Contents:
1. [Latency numbers](#1-latency-numbers)
2. [Handy conversions](#2-handy-conversions)
3. [The back-of-envelope method](#3-the-back-of-envelope-method)
4. [Sanity checks: what one box can do](#4-sanity-checks-what-one-box-can-do)

---

## 1. Latency numbers

### Where the numbers come from
The table in the lesson is a simplified version of "Latency numbers every programmer should know", popularised by Jeff Dean and Peter Norvig. Hardware has moved since (SSDs got much faster, networks a bit), but the *ratios* between tiers have stayed roughly stable, and the ratios are what you design with.

### A wider table (approximate)

| Operation | Approx. time | Think of it as |
|---|---|---|
| L1 cache reference | ~1 ns | free |
| Main memory reference | ~100 ns | 100× L1 |
| Read 1 MB sequentially from memory | ~10 µs | |
| NVMe SSD random 4 KB read | ~20–100 µs | ~1,000× RAM |
| Round trip inside one data center | ~0.5 ms | |
| Read 1 MB sequentially from SSD | ~0.2–1 ms | |
| HDD seek | ~5–10 ms | why random I/O on spinning disks hurts |
| Read 1 MB sequentially from HDD | ~5 ms | |
| Round trip US east ↔ US west | ~60–70 ms | |
| Round trip US ↔ Europe | ~80 ms | |
| Round trip US ↔ Australia | ~150–200 ms | |

### Physics sets the floor for networks
Light in optical fibre travels at roughly 200,000 km/s, about two-thirds of its speed in a vacuum. That is ~5 µs per km one way, or **~1 ms of round trip per 100 km** of fibre. Real routes are longer than the straight line and add router hops, so measured RTTs are often 1.5–2× the physical minimum. No amount of engineering beats this: the only fixes are fewer round trips or moving the data closer (replicas, edge caches, CDNs).

### Latency vs throughput
They are different axes. A link can have high bandwidth and high latency (a transatlantic cable) or low bandwidth and low latency (a slow LAN). Total time for one transfer is roughly:

```
time ≈ round trips × RTT + bytes / bandwidth + server time
```

For small API responses, the first term dominates. For large files, the second does. Ask which one you are fighting before picking a fix.

### Averages lie: percentiles and tail latency
Latency is a distribution, not a number. Report **p50** (median), **p99** and sometimes **p99.9**. Averages hide the slow tail that your heaviest users hit most often.

Fan-out makes the tail worse. If a page calls *k* backends in parallel and each is slow 1% of the time, the page is slow whenever *any* of them is:

```
P(page is slow) = 1 − 0.99^k
k = 1   → 1%
k = 10  → ~10%
k = 100 → ~63%
```

This is the core argument of Dean and Barroso's paper "The Tail at Scale". Mitigations: fewer fan-out calls, hedged requests (send a second copy after a short delay, use whichever answers first), and timeouts that return partial results.

### Gotchas
- **Sequential round trips multiply.** 30 calls × 1 ms is fine in one DC; the same loop across regions is 2.4 s (worksheet part 5).
- **The first request is not representative.** Cold connections, cold caches and JIT warm-up all inflate it. Lesson 003 counts the handshakes.
- **Cloud disks are network disks.** A network-attached block volume adds a network hop to every I/O, so its latency is closer to ~0.5–1 ms than to local NVMe's tens of µs.

**Drill:** worksheet part 5 has a page that loads 30 photos' metadata. (a) The batched fix sends one `WHERE id IN (...)` query. What is the page time for the same-DC and the cross-region case? (b) Instead of batching, a teammate runs the 30 queries **in parallel** in the same DC. Each query has a median of 1 ms but is slower than 50 ms 1% of the time. What share of page loads take more than 50 ms? (c) Which fix do you prefer, and why?

<details>
<summary>Check</summary>

- (a) One round trip: ~1 ms same DC, ~80 ms cross-region (plus a slightly bigger query). The round-trip count, not the query count, is what you fixed.
- (b) 1 − 0.99^30 ≈ 1 − 0.74 = **~26%** of page loads exceed 50 ms. Parallelism removes the sum but exposes you to the slowest of 30.
- (c) Batching: one round trip and one tail to worry about, not thirty. Parallel calls also use 30 connections from the pool per page view. A good answer mentions both the tail and the connection cost.

</details>

---

## 2. Handy conversions

### Time
| Period | Seconds (exact) | For mental math |
|---|---|---|
| 1 day | 86,400 | ~10^5 |
| 1 month | ~2.6M | ~2.5 × 10^6 |
| 1 year | ~31.5M | ~3 × 10^7 |

Rounding a day to 100,000 s makes your QPS ~15% low. That's fine for choosing an architecture; just remember which way you rounded.

### Requests per day to QPS
| Per day | Average QPS (approx.) |
|---|---|
| 1M | ~12 |
| 10M | ~120 |
| 100M | ~1,200 |
| 1B | ~12,000 |

### Size
Powers of two and powers of ten are close enough for estimates: 2^10 ≈ 10^3 (KB), 2^20 ≈ 10^6 (MB), 2^30 ≈ 10^9 (GB), 2^40 ≈ 10^12 (TB). Two more worth knowing: **2^32 ≈ 4.3 billion** (why 32-bit IDs run out) and **2^63 ≈ 9.2 × 10^18** (the max signed 64-bit integer, which never runs out).

Common field sizes:

| Thing | Approx. size |
|---|---|
| 64-bit integer or timestamp | 8 bytes |
| UUID (binary) | 16 bytes (36 bytes as text) |
| Short text (name, email) | 20–50 bytes |
| Postgres per-row overhead | ~24-byte header + 4-byte line pointer |
| Tweet-sized text | ~300 bytes |
| Compressed photo | 100 KB – few MB |
| Minute of HD video | tens of MB |

### Bits vs bytes
Network bandwidth is quoted in **bits** per second, storage in **bytes**. Multiply bytes by 8: 2.5 GB/s ≈ 20 Gbps. A 1 Gbps link moves at most ~125 MB/s, a 10 Gbps link ~1.25 GB/s. Forgetting the factor of 8 is the most common estimation mistake after forgetting peak.

### Peak factors
Average QPS is a planning fiction. Traffic follows daily cycles, and product launches, push notifications and TV adverts create spikes. Use 2–3× average for a steady global service, and 5–10× or more for a regional consumer app with a sharp evening peak or for event-driven traffic (ticket sales, flash sales).

**Drill:** redo worksheet parts 1–4 with exact seconds per day (86,400) instead of 100,000. Then compute: (a) photo storage per **month** with 3 replicas, (b) the metadata database size after **5 years** at 1 KB per photo (one copy, no indexes), (c) peak outbound bandwidth in Gbps if the peak factor is 5× instead of 3×.

<details>
<summary>Check</summary>

- Read QPS ≈ 500M / 86,400 ≈ **5,800**; write QPS ≈ **230**. About 15% higher than the rounded answers, same architecture.
- (a) 10 TB/day × 30 × 3 ≈ **900 TB/month**.
- (b) 20M × 1 KB = 20 GB/day; × 365 × 5 ≈ **36 TB**. That is no longer "easy" for one Postgres box once you add indexes and replicas. It points to partitioning by time or sharding (lesson 008), or to slimmer rows.
- (c) 5,800 × 500 KB ≈ 2.9 GB/s average ≈ 23 Gbps; × 5 ≈ **~115 Gbps** peak. Still a CDN problem.

</details>

---

## 3. The back-of-envelope method

### Write assumptions first, and label them
Every estimate is a chain of assumptions. Write each one on its own line so a reviewer can challenge the right link: "10M DAU (from the product brief)", "50 views per user per day (guess, compare to similar apps)". Mark which ones are guesses. When the answer drives a big decision, the guesses are what you go and measure.

### A repeatable layout

```
Assumptions:   users, actions/user/day, object sizes, read:write mix, retention
Traffic:       actions/day → average QPS → peak QPS        (reads and writes separately)
Storage:       new bytes/day → per year → × replicas → × index/overhead factor
Bandwidth:     peak QPS × response size → GB/s → × 8 → Gbps
Memory:        working set to cache (e.g. top 20% of daily reads)
Conclusion:    what this rules in and rules out
```

The **memory** line is often skipped and is useful. Skewed access (lesson 002) means caching the hottest ~20% of a day's reads often gives a high hit ratio.

### Round to one significant figure
Carry numbers as "5 × 10^3", not "5,787". You can multiply powers of ten in your head; you can't do 5,787 × 487 KB. Keep a note of whether each rounding pushed the result up or down so the errors don't all stack in one direction.

### Read:write ratio drives the shape
- **Read-heavy** (≥ 10:1): caches, CDNs, read replicas, denormalised read models.
- **Write-heavy** (logs, metrics, IoT): append-only storage, batching, partitioning by time, queues in front of the database.
- **Balanced** with strong consistency needs (payments): careful transactions, often a single primary per shard.

### Separate the data planes
Big blobs (photos, video, PDFs) go to object storage; small structured records (metadata) go to a database. Estimate them separately. They differ by 1,000× in size and need different systems. The worksheet's 10 TB/day vs 20 GB/day split is the typical pattern.

### Gotchas
- **Forgetting replication and indexes.** Raw data × 3 replicas × ~1.5–2 for indexes and overhead is common for databases.
- **Forgetting retention.** "Per year" is meaningless without "kept for how long". Logs kept 30 days and photos kept forever produce very different systems.
- **Precision theatre.** Four significant figures built on a guessed DAU look rigorous and are not.

**Drill:** the photo app adds **comments**. New assumptions: each user writes 5 comments a day, each comment is 200 bytes, and each photo view loads that photo's top 3 comments with one query. Using the layout above, compute comment write QPS (average and 3× peak), comment read QPS at peak, storage per year (3 replicas, ×2 for indexes and overhead), and say what one design decision this suggests.

<details>
<summary>Check</summary>

- Writes: 10M × 5 = 50M/day → ~**500 QPS** average, ~**1,500** peak.
- Reads: one per photo view → ~5,000 average, **~15,000 QPS** peak. Read:write ≈ 10:1.
- Storage: 50M × 200 B = 10 GB/day → ~3.65 TB/year one copy → × 3 × 2 ≈ **~22 TB/year**.
- Decision: comment reads equal photo views, so cache "top 3 comments per photo" (or store them on the photo's metadata record) instead of querying a comments table 15,000 times a second. Any answer that notices the read path dominates is good.

</details>

---

## 4. Sanity checks: what one box can do

### Rough per-instance capacities (approximate)
These assume reasonable hardware and simple operations. They are starting points for "one box or a hundred?", not benchmarks.

| Component | Rough capacity | Note |
|---|---|---|
| App server instance | hundreds to a few thousand req/s | depends entirely on work per request |
| Postgres / MySQL primary | thousands of simple writes/s, tens of thousands of indexed reads/s | heavy queries reduce this by orders of magnitude |
| Redis instance | ~100,000 simple ops/s | executes commands on one thread |
| Kafka broker | hundreds of MB/s | sequential disk I/O and batching |
| NGINX serving static files | tens of thousands of req/s | often limited by the network first |
| 10 Gbps network card | ~1.25 GB/s | |

### Little's Law: concurrency from QPS and latency
For any stable system:

```
in-flight requests = arrival rate × time each request spends inside
L = λ × W
```

1,000 QPS × 0.2 s per request = 200 requests in flight at any moment. This tells you how many worker threads, connections or pool slots you need. It also explains why a slow dependency can exhaust a connection pool: if latency jumps from 20 ms to 2 s, the same traffic needs 100× the concurrency. Postgres, for example, ships with `max_connections = 100` by default, which is one reason connection poolers such as PgBouncer exist.

### Use the checks to choose the boring option
If the estimate says 200 write QPS and 20 GB/day, one Postgres primary with a replica is enough, and you can say so with numbers. The value of estimation is often permission *not* to build a distributed system.

### Gotchas
- **Capacity is per bottleneck.** An app tier of 50 instances still shares one database. Find the narrowest component.
- **Utilisation targets.** Queueing delay grows sharply as a resource approaches 100% busy. Plan servers at ~50–70% of measured capacity at peak.
- **Benchmarks are for your workload.** A published "1M ops/s" figure usually uses tiny values, pipelining and many clients.

**Drill:** worksheet part 2 gives ~600 uploads/s at peak. A 500 KB upload from a phone takes about **2 s** end to end. (a) Using Little's Law, how many uploads are in flight at peak? (b) If one app instance can hold 200 concurrent uploads, how many instances are busy just receiving bytes? (c) Propose a design that removes this load from the app servers, and say what the app servers still do.

<details>
<summary>Check</summary>

- (a) 600/s × 2 s = **1,200** concurrent uploads.
- (b) 1,200 / 200 = **6** instances, before headroom or an AZ failure (lesson 004).
- (c) The app issues a short-lived **pre-signed upload URL** for object storage (supported by S3 and GCS); the phone uploads directly to the bucket. The app server only authorises the upload and later records metadata (~600 small writes/s at peak, fine for one primary). Mentioning that slow clients hold connections open, whatever the CPU cost, earns full marks.

</details>

---

## Further reading
- [Colin Scott: Latency numbers every programmer should know (interactive)](https://colin-scott.github.io/personal_website/research/interactive_latency.html)
- [Dean and Barroso: The Tail at Scale (Google Research)](https://research.google/pubs/the-tail-at-scale/)
- [Google SRE book: Service Level Objectives (on percentiles)](https://sre.google/sre-book/service-level-objectives/)
- [PostgreSQL docs: Connections and authentication settings (`max_connections`)](https://www.postgresql.org/docs/current/runtime-config-connection.html)
- [Amazon S3: Uploading objects with presigned URLs](https://docs.aws.amazon.com/AmazonS3/latest/userguide/PresignedUrlUploadObject.html)

Back to [the lesson](README.md).
