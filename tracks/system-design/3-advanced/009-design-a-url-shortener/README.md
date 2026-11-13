# 009 · Design a URL shortener

> Track: `system-design` · Level: advanced · Time: ~35–40 min

## Why it matters (2 min)
This is the first full design in the track, and the simplest system that still forces every real decision: estimates, key generation, a read-heavy cache, a choice between HTTP status codes with business consequences, and abuse. The goal isn't the "right" architecture; it's practising a **repeatable structure** for any design, and stating trade-offs out loud. Structure and judgment are what interviewers and design reviews actually grade.

## Core concepts (8–10 min)

**A design walkthrough in 8 steps** (use this for 009–012 and real design docs):

| Step | Time (45-min interview) | Output |
|---|---|---|
| 1. Functional requirements | 3 min | 3–5 must-have features; explicitly *out of scope* items |
| 2. Non-functional requirements | 2 min | Scale, latency target, availability, consistency, durability |
| 3. Estimates | 5 min | QPS (avg/peak), storage, bandwidth, read:write ratio (lesson 001) |
| 4. API | 3 min | Endpoints, key parameters, status codes (lesson 003) |
| 5. Data model | 3 min | Entities, keys, access patterns, which store and why |
| 6. High-level architecture | 7 min | Boxes and arrows that satisfy 1–5, nothing more |
| 7. Deep dives | 15 min | The 2–3 hardest parts, with alternatives compared |
| 8. Bottlenecks, trade-offs, 10× | 5 min | What breaks first; what you'd change at 10× scale |

Habits that matter more than the boxes: **ask before assuming**, **write numbers down**, **compare at least two options** for each hard decision, and **say what you're giving up**.

**URL-shortener-specific ideas:**
- *Key space:* base62 (`a–z A–Z 0–9`) codes: 62^6 ≈ 56.8 billion, 62^7 ≈ 3.5 trillion.
- *Key generation options:* hash the long URL and truncate (collisions to handle; same URL → same code); a global counter encoded in base62 (no collisions, but predictable and needs coordination); random codes with insert-if-absent (simple; retry on collision); a pre-generated key pool.
- *Redirect status:* `301` (permanent: browsers cache it, so fewer hits on you, but you lose click analytics and can't change the destination) vs `302`/`307` (temporary: every click reaches you).

## Hands-on (25–30 min)
Work through `exercise/worksheet.md` step by step (timebox each section; that's part of the practice), then compare with `solution/worksheet.md`. Don't look for a matching diagram; check whether you considered the same alternatives and trade-offs.

## Check yourself
1. Why might a product team insist on `302` over `301`, even though it costs more traffic?
2. What's the risk of sequential, counter-based short codes, and one way to keep the counter but hide it?
3. Redirects are 100× more common than creations. What does that ratio tell you about where to spend design effort?

<details>
<summary>Answers</summary>

1. With `301`, browsers cache the redirect and stop asking you, so you lose click analytics (often the business model), can't change or disable the destination (e.g. a link later found to be malware), and can't expire it reliably.
2. Codes are enumerable: anyone can walk `abc123`, `abc124`, ... and harvest every link, including "private" ones, and competitors can read your growth rate. Keep the counter for uniqueness but pass it through a reversible scramble (e.g. a keyed permutation of the ID space) before base62-encoding, or use random codes.
3. Optimise the read path: caching, a simple key-value lookup, maybe edge caching. The write path can be simple and even a bit slow (tens of writes/s).

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (the design walkthrough, key space and collisions, generating short codes, redirect status codes and caching), each with a drill
- [System Design Primer (see the Pastebin/bit.ly walkthrough)](https://github.com/donnemartin/system-design-primer)

## Next
→ [010 · Design a news feed](../010-design-a-news-feed/)
