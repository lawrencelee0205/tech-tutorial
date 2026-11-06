# Worksheet: limiting a public API (solution)

## 1. Token bucket math
- Burst of 50 on a full bucket: **20 allowed, 30 rejected**
- Steady 10 req/s for 10 s, starting from an empty bucket: tokens arrive at 5/s → **~50 allowed**, ~50 rejected. The bucket enforces the average rate once the burst allowance is spent.
- Any 60 s period: full bucket + 60 s of refill = 20 + 5 × 60 = **320 requests**. So "5/s with burst 20" is *not* the same as "300/min"; state limits in the form you enforce them.

## 2. Windows
- Fixed window: 100 requests at 12:00:59 (the end of one window) and 100 at 12:01:00 (the start of the next); each window sees 100, the backend sees 200 in ~2 s.
- Sliding window counter: 15 s into the current minute, 45 s (75%) of the previous minute is still inside the sliding window. Estimate = 30 + 100 × 0.75 = **105 > 100 → rejected** (`429`). With an exact log the answer depends on *when* in the previous minute those 100 arrived; the counter assumes they were spread evenly. That's usually close enough, which is why it's popular.

## 3. Distributed limits
**A, local 100/min each:** only accurate if each key's traffic spreads evenly. It doesn't when a client uses one keep-alive connection (an L4 LB pins all its requests to one instance → effective limit 100/min, the client is throttled at 10% of its quota), or when the LB is hash-based. Also wrong during deploys and autoscaling, when N changes. Fine for coarse protection, unfair for paid quotas.

**B, central Redis:**
- Cost: one round trip, ~0.5–1 ms, per request (use a single Lua script or `INCR` + `EXPIRE` pipelined, so it's one trip)
- Load: 50,000 ops/s. A single Redis node handles ~100k simple ops/s, so it fits, but with little headroom: shard keys over a small Redis cluster, or batch (each instance takes 10 tokens at a time from Redis and spends them locally).
- Redis down: fail open with a **local fallback limit** (e.g. the Option A numbers), so you lose precision, not availability or all protection.

**Choice:** for paid per-key quotas, B with a local fallback (the hybrid). Customers notice and complain when they're throttled below what they pay for; a millisecond is cheap. For pure DDoS-style protection, local limits at the edge are enough.

## 4. Retry storms
- t = 0: 10,000 rejected. t = 1 s: **all 10,000 retry at the same instant**, plus new traffic, so most are rejected again. t = 2 s: the same wave again. The synchronized waves keep the system overloaded long after the original cause is gone.
- Server: give **jittered `Retry-After` values** (e.g. random 1–10 s), shed early at the edge, and prioritize (let interactive traffic through, push batch traffic back further).
- SDK: **exponential backoff with full jitter** (wait random(0, base × 2^attempt)), honor `Retry-After` as a minimum, cap total retries, and use a retry budget (e.g. retries ≤ 10% of requests). Spread over 10 s, the same 10,000 clients become ~1,000 req/s instead of a 10,000-request spike.

## 5. Pick the limit
a) **Login:** per **account** (e.g. 5 failures / 15 min → slow down or CAPTCHA) *and* per **IP** (credential stuffing tries many accounts from one IP) *and* globally for anomaly alerting. Fail **closed**: this limit is a security control.

b) **Annual report:** a **concurrency limit** (e.g. max 2 in flight per customer, 20 globally), not requests/min: one request costs 20 s of DB time. Better still, make it async: `202 Accepted` + a job ID, generate in the background, cache the result.

c) **LLM chat:** **tokens per minute** (input + output) and a **daily spend cap** per user/tenant, plus requests/min as a backstop. One request can cost 100× another; counting requests alone doesn't bound cost. Fail closed on the spend cap.

d) **Public catalog:** per-IP token bucket at the CDN/edge (cheap rejection before it hits your servers), higher limits for authenticated API keys, and cache the responses so legitimate heavy readers cost almost nothing. Scrapers rotate IPs, so combine with bot detection; the limit is a cost control, not a wall.
