# 003 · Client-server and HTTP

> Track: `system-design` · Level: beginner · Time: ~25 min

## Why it matters (2 min)
Almost every design you'll draw has an arrow labelled "HTTP" on it, and most real latency, retry and API-misuse bugs hide inside that arrow. Knowing what a request actually costs (round trips, handshakes), which calls are safe to retry, and how to shape resources so clients can't misuse them is judgment you apply to every API review. A code generator will happily produce `POST /getUser`; it's your job to notice.

## Core concepts (8–10 min)

**Lifecycle of a request** to `https://api.example.com/orders/42` on a fresh connection:

```
client                                         server
  |--- DNS lookup (resolver, often cached) -->|      0–1 RTT to resolver
  |--- TCP SYN / SYN-ACK / ACK -------------->|      1 RTT
  |--- TLS 1.3 handshake -------------------->|      1 RTT  (TLS 1.2: 2 RTT)
  |--- GET /orders/42 ----------------------->|
  |<-- 200 OK + body -------------------------|      1 RTT + server time
```

A cold request costs ~3 round trips before the server does any work; a request on a **kept-alive** connection costs 1. Over an 80 ms link that's ~240 ms vs ~80 ms. That's why connection pooling, keep-alive and CDNs (which terminate TCP/TLS close to the user) matter so much.

**HTTP versions:**

| | HTTP/1.1 | HTTP/2 | HTTP/3 |
|---|---|---|---|
| Transport | TCP | TCP | QUIC (over UDP) |
| Requests per connection | One at a time (browsers open ~6 connections per host) | Many, multiplexed as streams | Many, multiplexed |
| Head-of-line blocking | Per connection | At TCP level: one lost packet stalls all streams | Only the affected stream |
| Handshake | TCP + TLS | TCP + TLS | Combined, 1 RTT (0-RTT on resumption) |
| Other | Text headers | Binary, header compression | Survives network changes (Wi-Fi → 4G) |

**Methods and idempotency.** *Safe* = no side effects (GET, HEAD, OPTIONS). *Idempotent* = doing it twice has the same effect as once (safe methods + PUT, DELETE). **POST and PATCH are not idempotent** by default, so a client, proxy or library must not blindly retry them on a timeout. To make a POST retryable, add an `Idempotency-Key` header the server dedupes on (you'll see this again in 011).

**Status codes that matter in reviews:**
- `200` OK, `201` Created (+ `Location` header), `204` No Content
- `301`/`308` permanent redirect, `302`/`307` temporary, `304` Not Modified (cache revalidation)
- `400` malformed, `401` not authenticated, `403` authenticated but not allowed, `404` not found, `409` conflict with current state, `422` well-formed but invalid, `429` too many requests
- `500` bug, `502` bad response from upstream, `503` temporarily unavailable (retry later), `504` upstream timed out

Rule of thumb: **4xx = the client must change something before retrying; 5xx (and 429) = the same request might succeed later.**

**REST resource design:** nouns not verbs (`/orders`, not `/createOrder`); plural collections and IDs (`/orders/42`); nest only for true ownership, one level deep (`/orders/42/items`); filter, sort and paginate with query params (`?status=paid&limit=50&cursor=...`); model actions that don't fit CRUD as sub-resources or state changes (`POST /orders/42/cancellation`); version the API (`/v1/...` or a header).

## Hands-on (10–15 min)
Fill in `exercise/worksheet.md`, then compare with `solution/worksheet.md`.

## Check yourself
1. A user is 100 ms RTT from your server. How long does a first HTTPS request take (TLS 1.3, DNS cached, server time ignored)? And a second request on the same connection?
2. A mobile client times out on `POST /transfers`. Why is retrying dangerous, and what makes it safe?
3. What's the difference between `401` and `403`?

<details>
<summary>Answers</summary>

1. TCP 1 RTT + TLS 1 RTT + request 1 RTT = **300 ms**. Reusing the connection: **100 ms**.
2. The first request may have succeeded and only the response was lost, so a retry could transfer money twice. Send an `Idempotency-Key` that the server stores with the result; a repeat with the same key returns the original result instead of executing again.
3. `401`: we don't know who you are (missing/invalid credentials; log in). `403`: we know who you are, and you're not allowed.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (request lifecycle, HTTP versions, methods and idempotency, status codes, REST resource design), each with a drill
- [MDN: An overview of HTTP](https://developer.mozilla.org/en-US/docs/Web/HTTP/Overview)
- [High Performance Browser Networking (free book)](https://hpbn.co/)

## Next
→ [004 · Load balancing](../004-load-balancing/)
