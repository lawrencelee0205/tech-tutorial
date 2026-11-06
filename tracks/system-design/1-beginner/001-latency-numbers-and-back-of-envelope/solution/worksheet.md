# Worksheet: photo-sharing app (solution)

Other answers within 2–5× are fine; the reasoning matters more than the digits.

## 1. Read traffic
- Views/day: 10M × 50 = **500M**
- Average QPS: 500M / 100k s ≈ **5,000** (exact: ~5,800)
- Peak QPS: ~**15,000**

## 2. Write traffic
- Uploads/day: 10M × 2 = **20M**
- Average QPS: 20M / 100k ≈ **200** (peak ~600)
- Read:write ≈ **25:1**. A read-heavy system: optimize reads with caches, a CDN and read replicas. Writes are modest; one primary database handles the metadata easily.

## 3. Storage
- Per day: 20M × 500 KB = **10 TB/day**
- Per year: 10 TB × 365 ≈ 3.6 PB, × 3 replicas ≈ **11 PB/year**
- So photos go in object storage (S3/GCS), never in the database. The DB only stores metadata (~1 KB per photo → 20 GB/day, easy).

## 4. Bandwidth
- 5,000 views/s × 500 KB = 2.5 GB/s ≈ **20 Gbps** average, ~60 Gbps at peak
- App servers shouldn't stream this. Serve images from a **CDN** in front of object storage; app servers only return URLs. The CDN also cuts latency for distant users.

## 5. Latency
- Same DC: 30 × 1 ms = **30 ms**. Acceptable, but wasteful.
- Cross-region: 30 × 80 ms = **2.4 s**. Broken.
- Fixes:
  1. **Batch**: one query `WHERE id IN (...)` or a join, so 1 round trip instead of 30 (the classic N+1 query fix)
  2. Run queries in parallel, cache metadata, or put the app in the same region as its database

**Lesson:** the *number of round trips* matters more than the speed of each one.
