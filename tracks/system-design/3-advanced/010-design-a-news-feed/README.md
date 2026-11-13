# 010 · Design a news feed

> Track: `system-design` · Level: advanced · Time: ~35–40 min

## Why it matters (2 min)
A home feed looks like one `SELECT ... ORDER BY created_at` until you multiply it by hundreds of millions of users. Then the central question becomes *when* to do the work: when someone posts, or when someone reads. That decision is driven by the shape of your social graph (how many people follow the biggest accounts) and by product tolerance for delay, which makes it a classic judgment call. The same push-vs-pull trade-off appears in notifications, activity streams and inbox designs.

## Core concepts (8–10 min)

**Fan-out on write (push):** when Alice posts, copy the post ID into every follower's precomputed feed (a capped list in Redis).

**Fan-out on read (pull):** when Bob opens his feed, fetch recent posts from everyone he follows and merge them.

```
PUSH                                         PULL
Alice posts ──▶ for each follower f:         Bob reads ──▶ for each followee a:
                  feed[f].prepend(post)                     posts[a].recent(20)
Bob reads   ──▶ feed[Bob].first(20)                       merge, sort, take 20
```

| | Push | Pull |
|---|---|---|
| Read cost | 1 lookup, very fast | One lookup per followee (hundreds), then a merge |
| Write cost | One insert per follower: **write amplification** | One insert |
| Freshness | Delay = fan-out time (seconds; minutes for huge accounts) | Always current |
| Wasted work | Fills feeds of users who never log in | None |
| Breaks on | **Celebrities**: one post → 50M inserts | Users who follow thousands of accounts; read latency |

**The celebrity problem.** Follower counts follow a power law: the median account has a few hundred followers, the top accounts have tens of millions. Pure push makes every celebrity post a 50M-write storm that delays everyone else's fan-out.

**Hybrid (what large feeds actually do):** push for normal accounts; **pull for accounts above a follower threshold** (e.g. 100k). At read time, merge the precomputed feed with recent posts from the few celebrities the reader follows; those celebrity posts are the hottest, most cacheable objects in the system. Also: don't push to inactive users; rebuild their feed with pull when they return.

**Other recurring ideas:**
- Store **IDs, not posts**, in feeds; *hydrate* (fetch post bodies, author info, like counts) at read time from caches. Deleted or hidden posts are filtered during hydration.
- Use **time-sortable IDs** (Snowflake-style: timestamp + machine + sequence) so ordering and cursors are cheap.
- **Cursor pagination** (`?cursor=<last post id>`), never offsets: the feed changes while you scroll.
- **Ranked feeds** split into *candidate generation* (push/pull as above) and *ranking* (a model scores a few hundred candidates). The fan-out question doesn't go away.

## Hands-on (25–30 min)
Work through `exercise/worksheet.md` using the 8-step structure from lesson 009, then compare with `solution/worksheet.md`.

## Check yourself
1. Why is pure fan-out on write a bad idea for an account with 50M followers?
2. Why store post IDs rather than full posts in each user's precomputed feed?
3. Alice deletes a post that's already been pushed into 2M feeds. How do you avoid 2M deletes?

<details>
<summary>Answers</summary>

1. One post = 50M feed inserts. That's minutes of fan-out capacity, delays every other user's posts queued behind it, and is mostly wasted on inactive followers. Pull celebrity posts at read time instead.
2. Memory (an ID is 8 bytes, a post is ~1 KB, a ~100× difference across hundreds of millions of feeds), and edits/deletes/like counts stay correct because the post is fetched fresh at read time.
3. Mark the post deleted at the source; hydration filters it out when any feed is read. Optionally clean feed entries lazily or in a low-priority background job.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (fan-out on write, fan-out on read, the celebrity problem and the hybrid, feed storage with IDs and cursors, ranked feeds), each with a drill
- [InfoQ: Timelines at Scale (Twitter, Raffi Krikorian)](https://www.infoq.com/presentations/Twitter-Timeline-Scalability/)

## Next
→ [011 · Design a payments system](../011-design-a-payments-system/)
