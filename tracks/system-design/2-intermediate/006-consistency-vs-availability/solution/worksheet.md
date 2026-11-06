# Worksheet: replicas, quorums and stale reads (solution)

## 1. Quorum math
Latency of a quorum = the round trip of the **W-th (or R-th) fastest** replica.

- Writes: W = 1 → **1 ms**, W = 2 → **70 ms** (us-east + us-west), W = 3 → **80 ms**
- Reads: R = 1 → **1 ms**, R = 2 → **70 ms**, R = 3 → **80 ms**

Configurations with W + R > 3, at 95% reads / 5% writes:

| W, R | Write | Read | Average |
|---|---|---|---|
| 3, 1 | 80 ms | 1 ms | 0.05 × 80 + 0.95 × 1 = **4.95 ms** |
| 2, 2 | 70 ms | 70 ms | **70 ms** |
| 1, 3 | 1 ms | 80 ms | 0.05 × 1 + 0.95 × 80 = **76.05 ms** |

**W = 3, R = 1** is fastest for this read-heavy workload, which is the PACELC "latency vs consistency" trade-off in numbers.

eu-west down:
- W = 3, R = 1: **writes fail** (can't get 3 acks); reads work. Fast, but fragile.
- W = 2, R = 2: **both work** (2 replicas left).
- W = 1, R = 3: writes work, **reads fail**.

So the latency-optimal choice is the least available for writes. Common compromise: W = 2, R = 2 for availability; or keep W = 3/R = 1 and accept failing writes during a regional outage if writes are rare and can be queued. And note: with only one fast local replica, "strongly consistent *and* low-latency everywhere" isn't on the menu.

## 2. Replication lag
- Backlog: (5,000 − 4,000) rows/s × 600 s = **600,000 rows**
- Time behind ≈ backlog / apply rate = 600,000 / 4,000 = **150 s** (~2.5 min)
- Catch-up: the replica gains 4,000 − 1,000 = 3,000 rows/s → 600,000 / 3,000 = **200 s** (~3.3 min)
- Users who just placed an order don't see it for up to ~2.5 minutes: they reorder (duplicates!) or contact support. Options: route "My orders" (or that user's reads for N seconds after a write) to the primary; throttle the batch job to ≤ 4,000 rows/s or run it against a separate replica; alert on replica lag, and have the read router fall back to the primary when lag exceeds a threshold.

## 3. Choose C or A
a) **Transfers: C.** Refuse rather than allow double-spending; customers accept "try again later" from a bank far more than a wrong balance.

b) **Cart: A.** Always let people add items, merge conflicting versions later (Amazon's Dynamo paper made exactly this choice: a deleted item reappearing is cheaper than a lost sale).

c) **Last seat: C** at the moment of booking. Browsing seat maps can be stale (A), but the reservation itself must be checked against one source of truth. Alternative: allow controlled overbooking and compensate, which is a business decision airlines actually make.

d) **Likes: A.** Count locally, reconcile later. Nobody is harmed by "1,203" vs "1,207".

e) **Usernames: C.** Uniqueness is a global invariant; two sides of a partition can't both safely grant "lawrence". Refuse or queue sign-ups with that name until healed.

f) **Catalog: A**, with a caveat on **price**: displaying a slightly stale price is fine, *charging* it may not be. Re-validate the price at checkout (the C part) and show the change.

## 4. Read-your-writes
1. **Read from the primary for ~N seconds after this user writes** (flag in session/cookie). Downside: more primary load; N must exceed worst-case lag (30 s during incidents) or the bug returns exactly when things are already bad.
2. **Version / LSN token:** the write returns its log position; the read goes to a replica that has replayed at least that position, else waits briefly or falls back to the primary. Downside: more complex routing; needs DB support and plumbing through every layer.
3. **Use the write's response:** the redirect page renders the title from the write result (or the client updates its UI optimistically). Downside: only fixes *this* page; other pages and other devices still see stale data.

Bonus: sticky routing of a user to one replica gives monotonic reads, but not read-your-writes by itself.
