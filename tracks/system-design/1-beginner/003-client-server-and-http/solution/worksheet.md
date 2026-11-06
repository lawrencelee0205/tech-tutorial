# Worksheet: an API for a far-away user (solution)

## 1. Request latency
- First request: DNS 30 + TCP 200 + TLS 200 + request 200 + server 20 = **650 ms**
- Kept-alive: 200 + 20 = **220 ms**. Connection reuse cuts two-thirds of the cost.
- TLS 1.2 (2 RTT handshake): 650 + 200 = **850 ms**
- With a Sydney edge: DNS 30 + TCP 10 + TLS 10 + request to edge 10 + edge→origin on the warm connection 200 + server 20 = **280 ms**. The handshakes now happen over a 10 ms link; only the one unavoidable trip to us-east is long. (Cacheable responses served by the edge itself: ~60 ms.)

**Lesson:** for distant users, *handshake round trips* dominate. Keep connections alive (and pooled between your own services), and terminate TLS close to the user.

## 2. HTTP/1.1 vs HTTP/2
- HTTP/1.1: 60 requests / 6 connections = 10 sequential rounds × 50 ms = **500 ms**
- HTTP/2: all 60 multiplexed on one connection ≈ **1 RTT ≈ 50 ms** (plus transfer time)
- HTTP/2 still runs on TCP: one lost packet blocks *every* stream until it's retransmitted (TCP head-of-line blocking), which hurts on lossy mobile networks. HTTP/3 (QUIC) does loss recovery per stream, so only the affected stream waits, and it merges the transport and TLS handshakes.

## 3. Safe to retry?
a) **Yes.** GET is safe and idempotent.

b) **No.** The order may already exist; a retry could create a duplicate. Needs an idempotency key or a client-generated order ID.

c) **Yes.** PUT sets state to a value; setting it twice ends in the same state.

d) **Yes.** Deleting an already-deleted item leaves the same state. (The second call may return `404` instead of `204`; the *effect* is still idempotent. Clients should treat that 404 as success.)

e) **No.** A relative change: applying it twice moves −100. Prefer an absolute value with a version check (`If-Match` / optimistic locking), or an idempotency key.

f) **Yes, if** the server stores the key with the result and returns the stored result on a repeat (and rejects the same key with a different body). That's what makes non-idempotent operations retryable.

## 4. Pick the status code
a) `201 Created` with a `Location: /users/123` header
b) `409 Conflict` (some APIs use `422`; either is defensible, `200` with an error body is not)
c) `400 Bad Request`
d) `422 Unprocessable Content` (or `400` with a field-level error)
e) `401 Unauthorized`
f) `403 Forbidden`, or `404` if you don't want to reveal that the order exists
g) `429 Too Many Requests` + `Retry-After`
h) `503 Service Unavailable` (+ `Retry-After` if you can estimate)
i) `504 Gateway Timeout` (the LB generates it, not the app)
j) `204 No Content`

Why it matters: clients, retry libraries, LBs and monitoring all branch on these. A `500` for a validation error triggers pointless retries and false alerts; a `200` with `{"error": ...}` hides failures from every dashboard.

## 5. Fix the API
| Before | After | Problem |
|---|---|---|
| `POST /getUserOrders {"userId": 7}` | `GET /users/7/orders` (or `GET /orders?user_id=7`) | A read disguised as POST: not cacheable, not safely retryable, verb in the URL |
| `GET /deleteOrder?id=55` | `DELETE /orders/55` | GET must be safe. Crawlers, link previews and prefetchers *will* call it and delete orders |
| `POST /orders/55/update {"status": "cancelled"}` | `POST /orders/55/cancellation` (or `PATCH /orders/55 {"status": "cancelled"}`) | Cancelling is a business action with rules (refunds, stock); modelling it explicitly makes it validatable and auditable |
| `GET /orders?page=9000` | `GET /orders?limit=50&cursor=<opaque>` | Offset pagination makes the DB scan and skip 9000 × page size rows, and rows shift when new orders arrive. Cursor (keyset) pagination is O(page) and stable |
