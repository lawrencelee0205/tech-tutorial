# Worksheet: caching decisions

## 1. Do the math
A product page reads from Postgres in 15 ms. Redis responds in 1 ms.

Average latency at a 70% hit ratio:

At 95%:

The DB handles 2,000 QPS before it struggles. Page traffic is 20,000 QPS. What minimum hit ratio keeps the DB alive?

## 2. Choose a strategy
For each, choose: cache it or not, the pattern, a TTL, and how to invalidate. One or two lines each.

a) Product catalog (name, description, images). Changes a few times a week.

b) A user's bank account balance shown after a transfer.

c) Live sports scoreboard viewed by 1M people, updated every few seconds.

d) "Number of likes" on a viral post, receiving 5,000 likes/second.

e) Logged-in user session data.

## 3. Debug it
After deploying a new version that changed the format of cached product objects, some pages crash for exactly one hour, then recover on their own. What happened, and how do you prevent it next time?
