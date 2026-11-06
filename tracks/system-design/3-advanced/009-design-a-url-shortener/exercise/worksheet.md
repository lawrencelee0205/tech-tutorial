# Worksheet: design a URL shortener

Prompt: *"Design a service like bit.ly. Users submit a long URL and get a short one; anyone opening the short URL is redirected."*

Given by the "interviewer" when you ask:
- **100M new short URLs per month**
- Redirects outnumber creations **100:1**
- Keep links for **5 years** by default
- Each stored record (code, long URL, owner, timestamps): ~**500 bytes**
- Peak = 3× average. A month ≈ 2.6M seconds.

Timebox each section. Write numbers down.

## 1. Requirements (5 min)
Functional (must-have):

Out of scope (say it explicitly):

Non-functional (latency target for redirects, availability, consistency, durability):

## 2. Estimates (5 min)
Writes: average and peak per second:

Redirects: average and peak per second:

Storage after 5 years:

How many characters does the short code need? (62^6 ≈ 56.8B, 62^7 ≈ 3.5T)

Cache size if you keep the ~20M URLs that receive most clicks on a given day:

Redirect bandwidth (each response ~500 bytes). Does it matter?

## 3. API (3 min)
Create:

Redirect (which status code, and why?):

Anything else (delete, stats)?

## 4. Data model (3 min)
Tables/collections and their keys:

Which kind of store, and why:

## 5. High-level architecture (5 min)
Draw the boxes for both the create path and the redirect path:

```



```

## 6. Deep dives (10 min)
**a) Generating short codes.** Compare at least three approaches (hash + truncate, counter + base62, random + insert-if-absent, pre-generated key pool). Pick one.

**b) Custom aliases** (`sho.rt/my-launch`). What can go wrong?

**c) Click analytics.** Counting clicks per link without slowing redirects:

**d) Abuse.** The shortener gets used to hide phishing links. What do you do?

## 7. Bottlenecks and trade-offs (3 min)
What fails first, and what did you trade away?

## 8. What changes at 10× (2 min)
1B new URLs/month and 100× that in redirects:
