# 003 · Deep dive: Client-server and HTTP

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a short written design or calculation extending `exercise/worksheet.md` (the Sydney user, the 60-request page, the retry table, the status codes, the API to fix). Each drill has a **Check** block with expected answers and criteria.

Round-trip times and sizes here are **approximate**. Protocol facts cite the relevant RFC so you can check them.

Contents:
1. [The lifecycle of a request](#1-the-lifecycle-of-a-request)
2. [HTTP versions](#2-http-versions)
3. [Methods and idempotency](#3-methods-and-idempotency)
4. [Status codes and error bodies](#4-status-codes-and-error-bodies)
5. [REST resource design](#5-rest-resource-design)

---

## 1. The lifecycle of a request

### DNS
The client asks a resolver for the server's IP. Answers carry a **TTL**, and resolvers, operating systems and browsers cache them. A short TTL (30–60 s) lets you move traffic quickly during failover; a long TTL (hours) saves lookups but means some clients keep using an old IP long after you change it. Some resolvers and clients also ignore low TTLs, so DNS-based failover is never instant.

### TCP: handshake and slow start
The three-way handshake costs one round trip before any data. Then **slow start** limits how much the server can send before it waits for acknowledgements. Modern Linux starts with an initial congestion window of 10 segments (RFC 6928), roughly **14 KB**, and roughly doubles it each round trip while there's no loss. So on a new connection:

| Response size | Round trips to deliver (approx.) |
|---|---|
| ≤ 14 KB | 1 |
| ≤ ~42 KB (14 + 28) | 2 |
| ≤ ~98 KB (14 + 28 + 56) | 3 |

Large first responses on cold connections are slower than bandwidth suggests. Keep-alive connections have already grown their window, which is another reason reuse matters.

### TLS
TLS 1.3 (RFC 8446) needs one round trip for a full handshake; TLS 1.2 needs two. TLS 1.3 also supports **0-RTT resumption**: a returning client sends data with its first flight. The catch: 0-RTT data **can be replayed** by an attacker, so servers should accept it only for idempotent requests (typically `GET`), or not at all.

### Connection reuse and pools
Between your own services, always use a connection pool with keep-alive. Size it with Little's Law from lesson 001 (concurrency = QPS × latency). Set separate timeouts for each phase: connect (short, ~1 s in a DC), TLS handshake, and the overall request deadline. One "30 s timeout" for everything hides where the time went.

### Gotchas
- **Idle connections die silently.** Load balancers and NATs drop idle connections after their own timeout. If the client's pool keeps a connection longer than the server or LB does, the next request on it fails. Keep the client's idle timeout shorter than the server's.
- **DNS caching in long-lived processes.** Some runtimes cache DNS results for the life of the process or a long default, so the app never notices a failover. Know your runtime's setting.

**Drill:** extend worksheet part 1 (Sydney user, RTT 200 ms, DNS 30 ms, server 20 ms, TLS 1.3). The first response is **40 KB** on a brand-new connection. (a) How many round trips does the body need with a 14 KB initial window, and what is the total time? (b) What does the same request cost on a warm, kept-alive connection whose window has already grown? (c) Through the Sydney CDN edge from the worksheet, which round trips get cheaper?

<details>
<summary>Check</summary>

- (a) 14 + 28 = 42 KB ≥ 40 KB, so **2 round trips** for the body (one more than the worksheet assumed). Total ≈ 30 + 200 (TCP) + 200 (TLS) + 200 × 2 (request + one extra data round trip) + 20 = **~850 ms**.
- (b) One round trip plus server time: **~220 ms**.
- (c) TCP, TLS and the slow-start round trips now happen over the 10 ms link to the edge. The edge-to-origin connection is warm, so its window is already large. Any answer that says "handshakes *and* slow start move to the short link" is right.

</details>

---

## 2. HTTP versions

### What each version changed
- **HTTP/1.1**: persistent connections by default; one request at a time per connection. Pipelining exists in the spec but browsers don't use it. Browsers open ~6 connections per host to get parallelism.
- **HTTP/2** (RFC 9113): one connection carries many **streams**, interleaved as binary frames. Headers are compressed (HPACK). Server push was part of the spec, but browsers have largely dropped support, so don't design around it. Browsers only use HTTP/2 over TLS, negotiated with ALPN during the handshake.
- **HTTP/3** (RFC 9114) over **QUIC** (RFC 9000): QUIC runs over UDP and includes TLS 1.3 in its own handshake. Loss recovery is per stream, and connections are identified by a connection ID rather than the IP/port pair, so they survive a phone switching networks.

### How clients find HTTP/3
A client usually connects first over TCP, and the server advertises HTTP/3 with an `Alt-Svc` response header (or a DNS `HTTPS` record). Later connections try QUIC. Some corporate networks block or throttle UDP, so clients must fall back to TCP. Never build a design that *only* works on HTTP/3.

### What it means for design
- **Domain sharding** (spreading assets over `img1.`, `img2.` to get more HTTP/1.1 connections) hurts under HTTP/2: more handshakes and no shared stream prioritisation. Undo it when you migrate.
- **Request bundling** (concatenating JS files to save requests) matters less with multiplexing, but each request still has overhead.
- **Long-lived HTTP/2 connections and load balancers**: gRPC runs on HTTP/2, so an L4 balancer pins every request on one connection to one backend (lesson 004).

**Drill:** redo worksheet part 2 (60 requests, RTT 50 ms) but with **no connections open yet** and TLS 1.3. Compare (a) HTTP/1.1 with 6 connections opened in parallel, (b) HTTP/2 on one connection, (c) HTTP/3. Ignore DNS, bandwidth and server time.

<details>
<summary>Check</summary>

- (a) Each connection needs TCP (1 RTT) + TLS (1 RTT) = 100 ms, opened in parallel; then 10 rounds × 50 ms = 500 ms. Total **~600 ms**.
- (b) 100 ms handshakes + 1 RTT for all 60 = **~150 ms**.
- (c) QUIC combines transport and TLS: 1 RTT handshake + 1 RTT for requests = **~100 ms** (less on 0-RTT resumption, for idempotent requests only).
- The handshake share grows as RTT grows, so the gap widens for distant users.

</details>

---

## 3. Methods and idempotency

### Definitions (RFC 9110)
| Method | Safe | Idempotent | Cacheable by default |
|---|---|---|---|
| GET, HEAD | yes | yes | yes |
| OPTIONS | yes | yes | no |
| PUT, DELETE | no | yes | no |
| POST | no | no | only with explicit freshness info (rare) |
| PATCH (RFC 5789) | no | no | no |

"Idempotent" is about the **effect on server state**, not the response. A second `DELETE` may return `404` and still be idempotent.

### Implementing an `Idempotency-Key`
The header is widely used (Stripe popularised it) and is being standardised in an IETF draft; there is no final RFC yet. The server side is a table keyed by client and key:

```sql
CREATE TABLE idempotency_keys (
    client_id     bigint      NOT NULL,
    idem_key      text        NOT NULL,
    request_hash  bytea       NOT NULL,          -- hash of method, path and body
    status        text        NOT NULL CHECK (status IN ('in_progress', 'completed')),
    response_code integer,
    response_body jsonb,
    created_at    timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (client_id, idem_key)
);
```

Request handling:
1. `INSERT ... status = 'in_progress'`. If the insert succeeds, run the operation and store the response, ideally in the same transaction as the side effect.
2. If the key exists and is `completed` with the same `request_hash`: return the stored response without running anything.
3. Same key, **different** `request_hash`: reject (a client bug).
4. Same key, still `in_progress`: a concurrent duplicate; return `409` and let the client retry later.
5. Delete keys after a retention window (24 hours is common) so the table doesn't grow forever.

### Optimistic concurrency with `ETag` and `If-Match`
For updates, conditional requests stop lost updates and make relative changes safe:

```
GET /accounts/5                 → 200, ETag: "v17", body {"balance": 100}
PUT /accounts/5                   If-Match: "v17", body {"balance": 50}
                                → 200, ETag: "v18"     (or 412 Precondition Failed if someone else changed it)
```

A retried `PUT` with `If-Match: "v17"` after it already succeeded gets `412`. The client then re-reads and sees the change already applied.

### Retry rules for clients
Retry only idempotent requests (or ones with an idempotency key), only on timeouts, connection errors, `429`, `503` and similar, with exponential backoff and jitter, honouring `Retry-After`. Cap retries with a budget (for example, retries ≤ 10% of requests), or one slow service turns into a retry storm.

**Drill:** worksheet 3e sent `PATCH /accounts/5 {"balance_delta": -50}`, which isn't safe to retry. Redesign it two ways: (a) with `ETag`/`If-Match`, writing out the request and response sequence for "first attempt times out, client retries"; (b) with an `Idempotency-Key`, saying which row in `idempotency_keys` makes the retry harmless. Then say which you would choose for a mobile banking app and why.

<details>
<summary>Check</summary>

- (a) `GET` → `ETag: "v17"`, balance 100. `PUT {"balance": 50}` with `If-Match: "v17"` times out (but succeeded, now `v18`). Retry with the same `If-Match: "v17"` → **412**. Client re-reads, sees 50 and `v18`, and knows the change landed. No double debit.
- (b) First attempt inserts `(client_id, key)` and completes it with the stored `200`. The retry finds a `completed` row with the same `request_hash` and replays the stored response.
- Choice: idempotency keys suit "commands" like debits and transfers and don't need a prior read; `If-Match` suits editing a resource's full state. A good answer picks the key for a debit and mentions storing it in the same transaction as the debit.

</details>

---

## 4. Status codes and error bodies

### A wider set of codes
| Code | Use |
|---|---|
| `202 Accepted` | work queued, not done; return a `Location` for a status resource (lesson 005) |
| `304 Not Modified` | conditional `GET` and the resource hasn't changed |
| `405 Method Not Allowed` | resource exists, method doesn't; include an `Allow` header |
| `412 Precondition Failed` | `If-Match` didn't match |
| `413 Content Too Large` | request body over the limit |
| `415 Unsupported Media Type` | wrong `Content-Type` |
| `429 Too Many Requests` | rate limited; add `Retry-After` (lesson 007) |
| `502 / 503 / 504` | upstream returned garbage / service unavailable / upstream timed out |

### Who generated the error?
Learn to read 5xx codes by source. A `502` or `504` usually comes from a proxy or load balancer, not your app: the app crashed, closed the connection, or was too slow. A `503` can come from either. Your logs must show *which hop* produced the response, or you will debug the wrong service.

### Error bodies: Problem Details
RFC 9457 defines a standard JSON error format, `application/problem+json`:

```json
{
  "type": "https://api.example.com/problems/invalid-field",
  "title": "Invalid field",
  "status": 422,
  "detail": "quantity must be greater than 0",
  "instance": "/orders/req-8f2a"
}
```

You can add extension members, such as a list of field errors. Whatever format you choose, use one for the whole API, and never put internal details (stack traces, SQL) in it.

### Retries by status
| Class | Retry? |
|---|---|
| 2xx, 3xx | no |
| 4xx except 408, 425, 429 | no: the client must change the request |
| 408, 429 | yes, after a delay (`Retry-After` if given) |
| 500 | maybe, idempotent requests only, small budget |
| 502, 503, 504 | yes for idempotent requests, with backoff |

**Drill:** add five cases to worksheet part 4 and pick a status code and any important header for each: (k) a 30 MB upload to an endpoint with a 10 MB limit; (l) a request with `Content-Type: text/xml` to a JSON-only API; (m) `PUT /orders/42` with a stale `If-Match`; (n) `POST /reports` that starts a 5-minute job; (o) `DELETE /orders` on a collection that doesn't allow it. Then write the Problem Details body for worksheet case (d), `"quantity": -3`.

<details>
<summary>Check</summary>

- (k) `413 Content Too Large`. (l) `415 Unsupported Media Type`. (m) `412 Precondition Failed`. (n) `202 Accepted` with `Location: /reports/{id}` (the client polls it, or gets a webhook). (o) `405 Method Not Allowed` with `Allow: GET, POST`.
- Body: `status` 422 (or 400, matching your answer to (d)), a stable `type` URI, a human `detail` naming the field, and no internal details. Bonus for a machine-readable field list such as `"errors": [{"field": "quantity", "reason": "must be > 0"}]`.

</details>

---

## 5. REST resource design

### Pagination: offset vs cursor
`?page=9000&size=50` becomes `OFFSET 449950 LIMIT 50`: the database reads and throws away 449,950 rows. Rows inserted while the user pages shift everything, so items repeat or go missing. **Cursor (keyset) pagination** remembers the last row seen and asks for rows after it, using an index. Each page costs about the same however deep you go. The cost: no "jump to page 9000", which few users need.

The cursor should be **opaque** to clients (for example, base64 of the last row's sort key), so you can change its contents later.

### PUT vs PATCH
- `PUT` replaces the whole resource with the body. Idempotent.
- `PATCH` applies a partial change. Two standard body formats: **JSON Merge Patch** (RFC 7396, send the fields to change, `null` deletes) and **JSON Patch** (RFC 6902, a list of operations). Merge Patch is simpler; it can't set a field to `null` or edit one item inside an array.

### Long-running operations
Don't hold an HTTP request open for minutes. Return `202 Accepted` with a status resource (`/reports/77`) that moves through `pending → running → done`, and include a link to the result when done. Load balancers and proxies often time out requests at 30–60 s anyway.

### Evolving an API without breaking clients
| Change | Safe? |
|---|---|
| Add an optional request field or a new response field | yes, if clients ignore unknown fields |
| Add a new endpoint or enum value | mostly; old clients may choke on unknown enum values |
| Rename or remove a field, change a type, make a field required | no: needs a new version |
| Change default sort order or page size | breaks clients silently |

Mobile apps make this harder: old versions stay installed for years, so you support old API versions for a long time.

**Drill:** worksheet part 5 replaced `GET /orders?page=9000` with a cursor. Design it fully for `GET /users/7/orders`, newest first, 50 per page. Write (a) the SQL for "the next page after cursor (`created_at`, `id`)", (b) the index that makes it fast, (c) what the cursor contains, and (d) how many rows the database reads for page 9,000 with offset vs cursor.

<details>
<summary>Check</summary>

```sql
SELECT id, created_at, status, total
FROM orders
WHERE user_id = $1
  AND (created_at, id) < ($2, $3)        -- strictly after the last row seen
ORDER BY created_at DESC, id DESC
LIMIT 50;
```
- (b) `CREATE INDEX ON orders (user_id, created_at DESC, id DESC);`
- (c) The last row's `created_at` and `id`, encoded opaquely (base64 JSON, optionally signed). `id` is the tie-breaker for equal timestamps, which an answer must include.
- (d) Offset: ~450,000 rows read and discarded; cursor: ~**50**.

</details>

---

## Further reading
- [RFC 9110: HTTP Semantics (methods, status codes)](https://www.rfc-editor.org/rfc/rfc9110)
- [RFC 9114: HTTP/3](https://www.rfc-editor.org/rfc/rfc9114)
- [RFC 9457: Problem Details for HTTP APIs](https://www.rfc-editor.org/rfc/rfc9457)
- [MDN: HTTP conditional requests](https://developer.mozilla.org/en-US/docs/Web/HTTP/Conditional_requests)
- [Stripe API docs: Idempotent requests](https://docs.stripe.com/api/idempotent_requests)
- [Ilya Grigorik: High Performance Browser Networking (free book)](https://hpbn.co/)

Back to [the lesson](README.md).
