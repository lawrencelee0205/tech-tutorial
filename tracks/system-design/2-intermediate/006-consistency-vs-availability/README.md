# 006 · Consistency vs availability

> Track: `system-design` · Level: intermediate · Time: ~25 min

## Why it matters (2 min)
As soon as data lives on more than one machine, replicas disagree for a while. Users see their own edits vanish, two people buy the last seat, a balance looks wrong. Whether a given screen may show slightly stale data, or must refuse to answer rather than be wrong, is a business decision per feature. Your job is to know the options, what each costs in latency and availability, and to ask the question.

## Core concepts (8–10 min)

**CAP**, stated precisely: when a **network partition** splits your replicas, each side must either refuse some requests (stay **Consistent**) or answer with possibly stale or conflicting data (stay **Available**). Partitions aren't optional, so the real choice is *what happens during one*.

**PACELC** adds the everyday case: if **P**artition, choose **A** or **C**; **E**lse (normal operation), choose **L**atency or **C**onsistency. Waiting for remote replicas to confirm costs round trips on *every* request, not just during failures. That's the trade-off you actually pay daily.

**Replication:**
- *Synchronous*: the primary waits for replicas before acknowledging. No data loss on failover, slower writes, and writes stall if a replica is unreachable.
- *Asynchronous*: acknowledge immediately, ship changes after. Fast, but replicas lag (normally ms, sometimes minutes under load), and failover can lose the last few writes.

**Anomalies from replication lag:**
- *Read-your-writes violation*: you save your profile, reload, and see the old one (the read hit a lagging replica).
- *Monotonic reads violation*: you see a new comment, refresh, and it's gone (the second read hit a more-lagged replica).

Fixes: read from the primary for a few seconds after a user writes; pass the write's log position/version and only read from a replica that has caught up to it; pin each user to one replica.

**Quorums (leaderless stores like Cassandra/Dynamo-style):** N replicas, a write waits for W acks, a read queries R replicas.

| N | W | R | W + R > N? | Survives (writes / reads) | Character |
|---|---|---|---|---|---|
| 3 | 2 | 2 | yes (4 > 3) | 1 down / 1 down | The balanced default |
| 3 | 3 | 1 | yes | 0 / 2 | Fast reads, fragile writes |
| 3 | 1 | 1 | no | 2 / 2 | Fast and available, reads may be stale |

**W + R > N** means every read set overlaps every write set, so a read sees the latest acknowledged write (with caveats: sloppy quorums, concurrent writes and clock-based conflict resolution can still surprise you). Write availability = N − W nodes may be down; read availability = N − R.

**Not all-or-nothing:** one product usually mixes levels. Strong for money movement, uniqueness and inventory; eventual for likes, view counts and feeds.

## Hands-on (10–15 min)
Fill in `exercise/worksheet.md`, then compare with `solution/worksheet.md`.

## Check yourself
1. N = 5. Which (W, R) pairs guarantee overlap, and which of them tolerates the most failures for both reads and writes?
2. In PACELC terms, why does a globally replicated, strongly consistent database have slower writes even when nothing is broken?
3. A user changes their display name and immediately sees the old one. Name two fixes.

<details>
<summary>Answers</summary>

1. Need W + R ≥ 6: (5,1), (4,2), (3,3), (2,4), (1,5). **(3,3)** tolerates 2 failures for both reads and writes.
2. "Else, latency vs consistency": every write must wait for acknowledgements from replicas in other regions, so it pays cross-region round trips (tens to hundreds of ms) on every request.
3. Route that user's reads to the primary for a short window after a write; or track the write's version/LSN and read from a replica only once it has caught up (or simply update the UI from the write's response).

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (CAP, PACELC, sync and async replication, replication-lag anomalies, quorums, mixing consistency levels), each with a drill
- [Martin Kleppmann: Please stop calling databases CP or AP](https://martin.kleppmann.com/2015/05/11/please-stop-calling-databases-cp-or-ap.html)
- [Jepsen: consistency models map](https://jepsen.io/consistency)

## Next
→ [007 · Rate limiting](../007-rate-limiting/)
