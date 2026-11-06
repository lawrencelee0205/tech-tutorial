# Worksheet: design a news feed

Prompt: *"Design the home feed for a social network: users post short text (with optional images), follow other users, and see a feed of posts from the accounts they follow."*

Given by the "interviewer" when you ask:
- **300M daily active users**, each opens the feed **10 times/day**
- **100M new posts/day**
- The average user follows **200** accounts. The largest accounts have **50M followers**
- Feed is reverse-chronological for now (ranking is a later phase)
- Post metadata ~**1 KB**; images live in object storage behind a CDN
- Peak = 3× average

## 1. Requirements (5 min)
Functional:

Out of scope:

Non-functional (feed latency, freshness, availability, consistency):

## 2. Estimates (5 min)
Feed reads per second (average, peak):

Posts per second (average, peak):

Average number of followers per account (hint: count follow edges):

Feed inserts per second with pure fan-out on write (average, peak):

Followee lookups per second with pure fan-out on read (average):

One post from a 50M-follower account: how many inserts, and how long would it take if fan-out workers can do 1M inserts/s in total?

Memory for a precomputed feed of the latest **200 post IDs** (16 bytes per entry: post ID + timestamp) per DAU:

Post metadata storage per year:

## 3. API (3 min)

## 4. Data model (5 min)
Posts, the follow graph, and the precomputed feeds. Which store for each, and how is each partitioned?

## 5. High-level architecture (5 min)
Draw the write path (posting) and the read path (loading the feed).

```



```

## 6. Deep dives (10 min)
**a) Push, pull or hybrid?** Decide and justify with your numbers. If hybrid, where's the threshold?

**b) Read path in detail.** What happens, step by step, when Bob opens his feed? How do you paginate?

**c) Edge cases.** Your own post must appear in your own feed immediately. Bob follows someone new. Alice deletes a post. A user who hasn't logged in for 3 months returns.

## 7. Bottlenecks and trade-offs (3 min)

## 8. What changes at 10× (2 min)
10× posts and engagement, and the product team wants a **ranked** feed:
