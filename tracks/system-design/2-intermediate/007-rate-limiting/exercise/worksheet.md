# Worksheet: limiting a public API

## 1. Token bucket math
Per-API-key bucket: capacity **20**, refill **5 tokens/s**.

The key has been idle for a minute and sends 50 requests at once. Allowed / rejected:

It then sends a steady 10 requests/s for 10 s. Roughly how many are allowed?

The maximum number of requests the key can get through in any 60-second period:

## 2. Windows
Limit: 100 requests per minute.

With a fixed window, how can a client get 200 requests through in about 2 seconds?

With a sliding window counter: the previous minute had **100** requests; the current minute has **30** so far, and we are **15 s** into it. Does request number 31 pass?

## 3. Distributed limits
The API runs on **10 instances** behind a load balancer. Limit: **1,000 requests/min per API key**. Platform total: **50,000 requests/s**.

Option A, local limits of 100/min per instance. When does this go wrong?

Option B, a central Redis counter per key. Extra cost per request, load on Redis, and what to do if Redis is down:

Which would you choose, and why?

## 4. Retry storms
At 12:00:00 an incident causes 10,000 clients to get a `429` with `Retry-After: 1`. Their SDK retries exactly after `Retry-After`, and on another `429` retries again after 1 s.

What does traffic look like over the next few seconds?

What should the server and the SDK do differently?

## 5. Pick the limit
For each endpoint: what do you limit, keyed by what, and roughly how?

a) `POST /login`:

b) `GET /reports/annual` (takes 20 s and lots of DB time):

c) `POST /v1/chat` that calls an LLM (cost scales with tokens):

d) `GET /products` on a public catalog hit by scrapers:
