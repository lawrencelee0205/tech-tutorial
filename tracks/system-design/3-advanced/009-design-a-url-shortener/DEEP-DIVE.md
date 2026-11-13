# 009 · Deep dive: Design a URL shortener

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small design or estimation task that extends `exercise/worksheet.md`. Write your answer on paper or under a "Drills" heading in your copy of the worksheet, then check it against the criteria given with the drill (expected numbers are included where there is one right answer).

All latency and throughput figures below are approximate, order-of-magnitude values.

Contents:
1. [The design walkthrough](#1-the-design-walkthrough)
2. [Key space and collisions](#2-key-space-and-collisions)
3. [Generating short codes](#3-generating-short-codes)
4. [Redirect status codes and caching](#4-redirect-status-codes-and-caching)

---

## 1. The design walkthrough

### What each step is really for
The 8 steps are a checklist against the most common failure in design reviews: a detailed architecture for the wrong problem.

| Step | The question it answers | Common mistake |
|---|---|---|
| 1. Functional requirements | What must it do, and what won't it do? | Designing features nobody asked for |
| 2. Non-functional requirements | How fast, how available, how correct? | Stating none, so every choice is unjustified |
| 3. Estimates | Which numbers drive the design? | Computing numbers, then never using them |
| 4. API | What's the contract with clients? | Skipping status codes and idempotency |
| 5. Data model | What are the access patterns? | Picking a database before listing queries |
| 6. Architecture | What's the simplest thing that meets 1–5? | Boxes for scale you don't have |
| 7. Deep dives | Where is it actually hard? | Spreading time evenly over easy parts |
| 8. Bottlenecks and 10× | What breaks first, and what did you give up? | Claiming nothing breaks |

### Questions worth asking in step 1–2
- *Who* are the users, and is there an account/owner model?
- Read:write ratio, and peak vs average traffic.
- How long is data kept? Can it be deleted?
- What happens on failure: is a stale answer OK, or must it refuse?
- Any abuse, legal or compliance constraints (phishing, takedowns, GDPR deletion)?

### Turn availability targets into minutes
"Very high availability" means nothing until it's a number. Downtime budgets (approximate):

| Availability | Per 30-day month | Per year |
|---|---|---|
| 99.9% | ~43 min | ~8.8 h |
| 99.95% | ~22 min | ~4.4 h |
| 99.99% | ~4.3 min | ~53 min |
| 99.999% | ~26 s | ~5.3 min |

Each extra nine roughly means another layer of redundancy (multi-zone, then multi-region) and automation instead of humans in the recovery path: a human can't even get paged and logged in within 4 minutes.

### Use your numbers
Every estimate should feed a decision. If you computed "~46 Mbps of bandwidth", say "so bandwidth isn't a driver" and move on. If you computed "3 TB", say which store that rules in or out. An estimate that changes nothing is wasted time in an interview and noise in a design doc.

### Write it down as a design doc
The same structure works as a written doc: context and goals, non-goals, estimates, proposal, **alternatives considered** (with why not), risks and open questions. The "alternatives considered" section is where reviewers learn whether you actually compared options.

**Drill:** turn the solution's non-functional requirements into budgets. (a) Redirects target 99.99% and creation 99.9%: how many minutes of downtime per 30-day month does each allow? (b) Given those budgets, which components sit on the redirect path and therefore need the stricter target? (c) Write one "alternatives considered" paragraph for the choice of store (KV store vs Postgres) in 3–4 sentences.
*Check:* (a) ~**4.3 min** and ~**43 min**. (b) Load balancer, redirect service, cache and the KV store/DB read path; the analytics pipeline and the create API do not, which is why click events are asynchronous. (c) Your paragraph names both options, the deciding factor (access pattern, team experience, growth) and what you give up.

---

## 2. Key space and collisions

### The arithmetic
- Base62 with *k* characters gives 62^*k* codes: 62^6 ≈ 56.8 billion, 62^7 ≈ 3.5 trillion, 62^8 ≈ 218 trillion.
- With *n* codes in use, a fresh random code collides with probability **n / 62^k**. Expected attempts per insert are 1 / (1 − n/62^k): very close to 1 while the space is sparse.
- **Birthday bound:** if you *don't* check for collisions, the chance that *some* pair of random codes collides reaches 50% after only about 1.18 × √(62^k) codes. For 7 characters that's ~2.2 million codes, a few days of traffic at 100M/month. Random codes are fine *only* with insert-if-absent.

### Codes are not secrets
Anyone can type random codes. With *n* links in use, each guess hits a real link with probability n / 62^k. At 6B of 3.5T that's about 1 in 590. Defences:
- Rate-limit redirects per IP and alert on high 404 rates (enumeration looks like a burst of misses).
- Longer codes (or a separate unguessable token) for "unlisted" links.
- Tell users that shortened links are public.

### Alphabet choices
- Base62 is case-sensitive. Some systems lowercase URLs (email clients, people typing), which breaks codes. Base36 (`0–9a–z`) avoids that at the cost of length: 36^8 ≈ 2.8 trillion, so 8 characters to match 7 in base62.
- Drop look-alike characters (`0/O`, `1/l/I`) if people will read codes aloud or from print. It costs a few characters of alphabet and therefore space.
- Filter out codes that spell offensive words: a random generator will eventually produce them.

### Encoding an integer as base62
```python
ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"

def base62(n: int, width: int = 7) -> str:
    out = []
    while n:
        n, r = divmod(n, 62)
        out.append(ALPHABET[r])
    return "".join(reversed(out)).rjust(width, ALPHABET[0])

# base62(61) == "000000z", base62(62) == "0000010", base62(62**7 - 1) == "zzzzzzz"
```

**Drill:** extend worksheet section 2 ("how many characters"). (a) After 5 years (6B codes), what fraction of random inserts collide with 6 characters, and with 7? What are the expected attempts per insert for 6 characters? (b) An attacker makes 100 redirect requests per minute from one IP (just under your limit). How many real links do they find per hour with 7-character codes at 6B in use? (c) How many codes could you create without checking before reaching a 50% chance of any collision with 7 characters?
*Check:* (a) 6 chars: 6B / 56.8B ≈ **10.6%**, ~**1.12** attempts; 7 chars: ≈ **0.17%**. (b) 6,000 guesses/h ÷ ~590 ≈ **10 links/hour**, which is why per-IP limits alone aren't protection and you also alert on 404 rates. (c) About **2.2 million**.

---

## 3. Generating short codes

### Random plus insert-if-absent
The simplest design that scales: generate a random code, insert it only if absent, retry on conflict.

```sql
-- Postgres: returns a row only if the insert happened
INSERT INTO urls (code, long_url, owner_id, created_at)
VALUES ($1, $2, $3, now())
ON CONFLICT (code) DO NOTHING
RETURNING code;
```

In DynamoDB the same idea is a `PutItem` with `ConditionExpression: attribute_not_exists(code)`. Use a cryptographically secure random source (e.g. Python's `secrets`), not a seeded PRNG, so codes aren't predictable from earlier ones.

### Counter ranges
A global counter guarantees uniqueness with no retries. To avoid a round trip per create, each server leases a range of IDs (say 1,000) from a counter store and hands them out locally. A crashed server loses the rest of its range, which is harmless when the space is trillions. The counter store is a single point of failure for *creation only*; leasing ranges means it can be down for a while without anyone noticing.

### Hiding the counter: a keyed permutation
Sequential codes leak growth and are enumerable. A **keyed permutation** maps each counter value to a unique, random-looking value in the same range, so uniqueness is preserved. A small Feistel network does this:

```python
import hashlib, hmac

def scramble(n: int, key: bytes, rounds: int = 4) -> int:
    """Keyed permutation of 0 .. 2**40 - 1 (balanced Feistel, 20-bit halves)."""
    mask = (1 << 20) - 1
    left, right = n >> 20, n & mask
    for r in range(rounds):
        digest = hmac.new(key, bytes([r]) + right.to_bytes(3, "big"), hashlib.sha256).digest()
        left, right = right, left ^ (int.from_bytes(digest[:3], "big") & mask)
    return (left << 20) | right

# base62(scramble(1, key)), base62(scramble(2, key)), ... look unrelated,
# and no two counter values ever map to the same code.
```

2^40 ≈ 1.1 trillion fits in 7 base62 characters (62^7 ≈ 3.5 trillion). Keep the key server-side: anyone with it can reverse the mapping. This hides order; it doesn't make links private.

### Comparing the options on what matters

| | Random + conditional insert | Counter + scramble | Hash of URL | Key pool |
|---|---|---|---|---|
| Coordination | None | Range lease | None | Pool service |
| Collisions | Rare retries | Never | Must handle | Never |
| Same URL → same code | No | No | Yes (often unwanted) | No |
| Enumerable | No | No (if key is secret) | No | No |
| Extra infrastructure | None | Counter store | None | Pool DB + service |

### Custom aliases share the namespace
Random codes and custom aliases live in one table, so a random code can collide with an alias and vice versa. The conditional insert handles both. Reserve system paths (`api`, `admin`, `static`, `favicon.ico`, `robots.txt`) before launch, or a user will claim one.

**Drill:** design the counter + scramble variant for worksheet section 6a. (a) At the peak of ~120 creates/s with ranges of 1,000 IDs per lease, how many lease requests per second hit the counter store? (b) The counter store is down for 10 minutes. With 20 API servers each holding a fresh range, roughly how long can creation continue? (c) After 5 years (6B IDs used), what fraction of the 2^40 scrambled space is used, and does the code still fit in 7 characters?
*Check:* (a) 120 / 1,000 = **0.12 leases/s** (one every ~8 s). (b) 20 × 1,000 = 20,000 IDs ÷ 120/s ≈ **170 s**, under 3 minutes, so larger ranges (or a standby counter) are needed to ride out 10 minutes. (c) 6B / 1.1T ≈ **0.55%**; yes, 2^40 < 62^7. Your answer should say that the scramble key is a secret to rotate carefully (changing it changes future codes, not existing ones).

---

## 4. Redirect status codes and caching

### The four redirects

| Code | Meaning | May change POST to GET? | Cacheable by default? |
|---|---|---|---|
| `301 Moved Permanently` | Permanent | Yes (historical browser behaviour) | Yes, heuristically |
| `302 Found` | Temporary | Yes (historical browser behaviour) | Only with explicit `Cache-Control`/`Expires` |
| `307 Temporary Redirect` | Temporary | No, method and body preserved | Only with explicit headers |
| `308 Permanent Redirect` | Permanent | No, method and body preserved | Yes, heuristically |

For a shortener, clicks are `GET`, so the method rule rarely matters. The real choice is permanent vs temporary. "Heuristically cacheable" (RFC 9110) means a browser or proxy may cache the response even with no caching headers, and browsers often keep permanent redirects for a long time. Once a 301 is cached, you can't take it back.

### Control caching explicitly
Whatever code you choose, send explicit headers so behaviour doesn't depend on heuristics:

```http
HTTP/1.1 302 Found
Location: https://example.com/very/long/path?utm_source=x
Cache-Control: private, max-age=0
Referrer-Policy: no-referrer-when-downgrade
```

- `private, max-age=0` (or `no-store`): every click reaches you.
- `public, max-age=60` with a CDN in front: the edge answers repeat clicks for up to a minute, and disabling a link takes up to a minute unless you also purge the CDN.
- `s-maxage` sets the shared-cache (CDN) lifetime separately from the browser's.

### Click counting gotchas
- **Link-preview bots.** Chat apps and social networks fetch a URL when it's pasted, to build a preview. Filter known crawler user agents, or your click counts include every paste.
- **Prefetching and security scanners.** Email security gateways open links to scan them, sometimes before the recipient does.
- **`HEAD` requests** should get the same redirect but not count as clicks.
- **Edge caching** means clicks served by the CDN never reach your redirect service. Count them from CDN logs, or keep TTLs at zero for links whose owners pay for analytics.

### Edge cases worth a sentence in a design review
- Validate long URLs: only `http`/`https` schemes (no `javascript:` or `data:`), a length cap (a couple of thousand characters is a common practical limit), and no redirect to your own short domain (loops).
- Unknown codes get `404`; disabled codes get `410 Gone` or an interstitial page.

**Drill:** worksheet section 8 (10× scale) suggests edge caching. A viral link receives **50,000 clicks/s** worldwide, served from **200** CDN edge locations, with `s-maxage=60`. (a) At most how many requests per second for that link reach your origin? (b) The link is reported as phishing. Without a CDN purge, how long can the edge keep serving the redirect? (c) The owner wants exact click counts. Name two ways to get them with edge caching on.
*Check:* (a) Each location refetches at most once per 60 s: 200 / 60 ≈ **3.3 requests/s** (a little more in practice, as edges may refetch independently per server). (b) Up to **60 s**, so your abuse process must call the CDN's purge API. (c) Any two of: count from CDN request logs, send the analytics event from the edge (an edge function), or set `max-age=0` for analytics-enabled links and accept the origin load.

---

## Further reading
- [RFC 9110: HTTP Semantics, redirection 3xx](https://www.rfc-editor.org/rfc/rfc9110#name-redirection-3xx)
- [RFC 9111: HTTP Caching](https://www.rfc-editor.org/rfc/rfc9111)
- [MDN: HTTP redirections](https://developer.mozilla.org/en-US/docs/Web/HTTP/Redirections)
- [PostgreSQL: INSERT ... ON CONFLICT](https://www.postgresql.org/docs/current/sql-insert.html)
- [Google SRE book: Service Level Objectives](https://sre.google/sre-book/service-level-objectives/)
- [System Design Primer](https://github.com/donnemartin/system-design-primer)

Back to [the lesson](README.md).
