# 014 · Deep dive: API styles: REST, RPC, GraphQL and gateways

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small design or estimation task that extends `exercise/worksheet.md` (the food-delivery platform). Write your answer on paper or under a "Drills" heading in your copy of the worksheet, then check it against the criteria given with the drill (expected numbers are included where there is one right answer).

All latency, memory and throughput figures below are approximate, order-of-magnitude values. Measure your own system before relying on them.

Contents:
1. [Choosing a style](#1-choosing-a-style)
2. [The fetching trade-off and caching](#2-the-fetching-trade-off-and-caching)
3. [Evolution and versioning](#3-evolution-and-versioning)
4. [Gateways and backends for frontends](#4-gateways-and-backends-for-frontends)
5. [Push: webhooks, SSE and WebSockets](#5-push-webhooks-sse-and-websockets)

---

## 1. Choosing a style

### Start from the client, not the technology
The most useful question is **who controls the client, and how fast can it change?**

| Client | You control it? | Upgrade speed | Usual choice |
|---|---|---|---|
| Another service in your company | Yes | Days (same deploy pipeline) | gRPC, or REST if the org standard is HTTP/JSON |
| Your own web app | Yes | Minutes (next page load) | REST via a BFF, or GraphQL |
| Your own mobile app | Partly | Months (users don't update) | REST via a BFF, or GraphQL; very conservative evolution |
| Third-party partners / public developers | No | Years | REST + OpenAPI, webhooks; stable, boring, documented |

Partners want `curl`, readable JSON, standard auth and HTTP status codes. Internal services want typed contracts, compact payloads, streaming and deadlines. Screen-heavy apps want to fetch "this screen's data" in one round trip. One company often uses all three styles, each at a different boundary.

### Coupling
Every style couples the client to *something*:
- **RPC** couples it to operations (`CancelOrder`). Easy to read, easy to add, but the operation list tends to grow into a mirror of the server's internals.
- **REST** couples it to resources and their representations. Generic tools (caches, proxies, `curl`) understand it without knowing your domain.
- **GraphQL** couples it to the schema graph. Clients can combine fields freely, so the server must support every combination it exposes, including slow ones.

The more freedom the client has, the more the server must defend itself: query cost limits for GraphQL, pagination limits for REST, deadlines and message size limits for gRPC.

### Errors look different in each style

| Style | Failure signal | Partial success | Monitoring gotcha |
|---|---|---|---|
| REST | HTTP status (`404`, `409`, `503`) | Rare; usually all or nothing | Standard dashboards just work |
| gRPC | `grpc-status` in trailers (HTTP status is usually 200) | No, per call | Need gRPC-aware metrics |
| GraphQL | Often HTTP 200 with an `errors` array next to `data` | **Yes**: some fields null, others filled | A 200-only dashboard hides failures; count `errors` |

### gRPC in the browser
Browsers can't speak native gRPC (no access to HTTP/2 trailers from JavaScript). Options: **gRPC-Web** through a proxy such as Envoy, the **Connect** protocol (works over HTTP/1.1 and HTTP/2, also serves gRPC clients), or a REST/JSON front door generated from the `.proto` (e.g. gRPC-Gateway). Each adds a translation layer you have to run and debug.

### TCP vs UDP, briefly

| | TCP | UDP |
|---|---|---|
| Delivery | Reliable, ordered, retransmits | Best effort; may drop, duplicate, reorder |
| Connection | Handshake, per-connection state | None |
| Head-of-line blocking | Yes: a lost packet stalls later data | No |
| Used by | HTTP/1.1, HTTP/2, gRPC, WebSockets, databases | DNS, VoIP, video calls, games, QUIC (HTTP/3) |

You choose UDP directly only when stale data is worse than lost data (a voice packet that arrives late is useless). Otherwise use TCP or QUIC and let the protocol handle reliability.

**Drill:** for worksheet section 1, write one line per interface naming the style and the *client property* that decided it (who controls it, upgrade speed, need for caching or streaming). Then name one interface where a second style would also be defensible, and what would tip the decision.
*Check:* partner API → REST (+ webhooks), because you don't control partners; internal calls → gRPC (or REST if that's the org standard); mobile and web → BFF over REST or GraphQL. Strong answers mention that "the team already runs X well" is a legitimate tie-breaker, and that the admin tool can be plain REST or GraphQL depending on how many entities each screen joins.

---

## 2. The fetching trade-off and caching

### Over-fetching and under-fetching in REST
REST endpoints serve many clients, so their responses are generic. Ways to narrow the gap without switching styles:
- **Sparse fieldsets:** `GET /restaurants?fields=id,name,rating` (JSON:API uses `fields[restaurants]=...`).
- **Includes / compound documents:** `GET /orders/42?include=items,courier` returns related objects in one response.
- **Screen-shaped endpoints** in a BFF: `GET /home` returns exactly the home screen (section 4).

Each one moves some flexibility to the client and some complexity to the server; none is free.

### N+1 in GraphQL, and DataLoader
Resolvers run per field, per object. This query:

```graphql
query Home {
  restaurants(first: 30) { id name rating deliveryEta }
}
```

with naive resolvers makes 1 call for the list, 30 to the ratings service and 30 to the logistics service. A **DataLoader** collects keys requested in the same tick and issues one batched call:

```js
const ratingLoader = new DataLoader(ids => ratingsClient.getMany(ids)); // one call per batch
const resolvers = {
  Restaurant: { rating: (r, _, ctx) => ctx.ratingLoader.load(r.id) },
};
```

Create loaders **per request** (in `ctx`), so one user's cached data never leaks into another user's response. The downstream service must offer a batch endpoint (`getMany(ids)`), which is an API design decision for that team.

### Protecting a GraphQL server
Clients write the queries, so put limits on them: maximum depth, a cost or complexity score per query (e.g. list fields cost their `first` argument), pagination required on lists, timeouts per request. For first-party apps, **persisted queries** (only queries registered at build time are allowed, sent by hash) cut both abuse and bandwidth. Whether to disable schema introspection in production is debated; it hides little from a determined attacker but reduces casual probing.

### HTTP caching
REST `GET` responses get caching from browsers, CDNs and proxies for free, keyed on the URL:

```http
GET /restaurants/42/menu
200 OK
Cache-Control: public, max-age=60
ETag: "menu-42-v17"

# later, revalidation:
GET /restaurants/42/menu
If-None-Match: "menu-42-v17"
304 Not Modified          (no body sent)
```

| Style | Shared HTTP cache (CDN) | What you do instead |
|---|---|---|
| REST `GET` | Yes, by URL | Set `Cache-Control`, `ETag`, `Vary` correctly |
| GraphQL `POST /graphql` | No | Persisted queries over `GET`; normalised client cache by object ID; server-side response or resolver caches |
| gRPC | No | Cache inside the service or client (Redis, in-process) |

Mark anything user-specific `private` (or don't cache it) so a CDN never serves one user's data to another (lesson [002](../../1-beginner/002-caching-strategies/)).

**Drill:** extend worksheet section 2c. The home query now also shows each restaurant's top 3 dishes (from the menu service) and each dish's photo URL (from the media service): `restaurants(first: 30) { rating deliveryEta topDishes(first: 3) { photoUrl } }`. (a) How many downstream calls does one query make with naive resolvers, and with one DataLoader per service? At the peak of **2,000 queries/s**, what is that per second? (b) Menus are read **20,000 times/s** across **5,000** distinct restaurants. With a REST `GET` cached at the CDN for 60 s, roughly how many requests per second reach the origin if the CDN behaves like one shared cache? What if it has 30 locations that each miss independently? Compare with GraphQL `POST` and no CDN caching.
*Check:* (a) naive: 1 + 30 + 30 + 30 + 90 = **181 calls** per query, ~**362,000/s**; batched: one call per level per service = **5 calls**, ~**10,000/s**. Batching depends on each service offering a "get many" endpoint. (b) ~5,000 / 60 ≈ **83/s** with one shared cache; at most 30 × 83 ≈ **2,500/s** with 30 independent locations (fewer in practice, since not every menu is hot everywhere); **20,000/s** with uncached `POST`. Your answer should say that a 60 s TTL is a product decision (can a menu be a minute stale?).

---

## 3. Evolution and versioning

### What breaks a client

| Change | Breaking? | Notes |
|---|---|---|
| Add an optional response field | No | If clients are **tolerant readers** (ignore unknown fields) |
| Add an optional request field with a safe default | No | |
| Add a required request field | **Yes** | Old clients don't send it |
| Rename or remove a field | **Yes** | In protobuf a rename is wire-compatible but breaks generated code and JSON mapping |
| Change a field's type or units (`int` minutes → object) | **Yes** | |
| Make a response field nullable (GraphQL `String!` → `String`) | **Yes** | Clients assumed it was always present |
| Add an enum value | **Risky** | Breaks clients with exhaustive `switch`; document "handle unknown values" from day one |
| Change default sort, page size or rate limit | Behavioural break | No schema diff shows it |

### Versioning strategies

| Strategy | Example | Pros | Cons |
|---|---|---|---|
| URL major version | `/v1/orders`, `/v2/orders` | Obvious, easy routing at the gateway | Big-bang migrations; two codebases to run |
| Header / media type | `Accept: application/vnd.example.v2+json` | Clean URLs | Harder to test with a browser or `curl` |
| Date-based, per account | Stripe's `Stripe-Version: 2024-...` | Clients upgrade one small step at a time; server keeps translation layers | Needs disciplined internal tooling |
| No versions, only additions | GraphQL with `@deprecated`; protobuf field numbers | One API; no forks | Needs usage tracking before anything is removed |

Whatever you choose, removal is a process, not a commit: announce, mark deprecated (the `Deprecation` and `Sunset` HTTP response headers exist for this), measure who still calls it, contact them, then remove. For GraphQL, field-level usage metrics tell you exactly which clients still select a deprecated field.

### The mobile long tail
You can't redeploy users' phones. Typically a sizeable share of users runs app versions that are months old. Plan for it:
- Treat every field a shipped app reads as frozen until that version's usage is negligible.
- Ship a **minimum supported version** check (the app asks at start-up and shows "please update" below it) before you need it.
- Prefer a BFF that adapts new backend shapes to old app versions over changing core services for each app release.

**Drill:** worksheet section 6 renames `eta_minutes` (an integer) to `eta: { min, max }`. Write the rollout plan as dated steps for a REST BFF, and say what changes if the same API were GraphQL. Assume 8% of users are on app versions older than 6 months.
*Check:* add `eta` *alongside* `eta_minutes` (additive, non-breaking); new app versions read `eta`; keep serving `eta_minutes` (derived from `eta.max` or the midpoint, decide which and document it) until usage by old versions is low; then use the minimum-version gate, and only then remove. In GraphQL: add `eta`, mark `etaMinutes @deprecated(reason: ...)`, watch field usage, remove later; no `/v2` needed.

---

## 4. Gateways and backends for frontends

### Who does what

| Layer | Owns | Should not own |
|---|---|---|
| Edge / API gateway (shared) | TLS termination, token validation, rate limits, routing, CORS, request IDs, access logs | Business rules, per-screen shapes |
| BFF (one per client type) | Aggregation, screen-shaped responses, client-specific auth flows, adapting versions | Core domain rules (pricing, order state) |
| Domain services | Business logic, data, authorization decisions | Knowledge of particular screens |

Common products: Envoy, NGINX, Kong, and cloud gateways such as AWS API Gateway or Azure API Management. GraphQL federation (one supergraph composed from per-team subgraphs) is an alternative to hand-written BFFs when many teams contribute to the same client data.

### Offloading auth, safely
The gateway validates the token (signature, expiry, audience) and forwards the caller's identity to services. Services still make the **authorization** decision ("may user 7 cancel order 42?"), because only they know the data. Services must only accept identity headers from the gateway: enforce it with network policy or mutual TLS, or anyone inside the network can claim to be any user.

### Aggregation latency
Every client round trip on mobile costs ~100–200 ms; a hop inside one data centre costs ~1 ms (approximate). Aggregation trades many expensive round trips for many cheap ones:

```
client-side, sequential:  [RTT+A][RTT+B][RTT+C][RTT+D]...          N × RTT + sum(service times)
client-side, parallel:    [RTT + max(A,B,C,D)][RTT + E][RTT + F]   rounds × RTT + per-round max
BFF:                      [RTT + (max(A..D) + E + F + small hops)] 1 × RTT + critical path
```

### Partial failure in an aggregator
An aggregator is only as fast as its slowest required call. Decide per downstream:
- **Required** (restaurant list): fail the request if it fails.
- **Optional** (recommendations, promotions): give it a short timeout and drop that section of the response, with a flag so the client can render a fallback.

Without this, the slowest, least important service sets the latency of the whole screen.

### Risks
- **Bottleneck and blast radius:** every request passes through the gateway. Run it stateless, horizontally scaled, behind a load balancer ([004](../../1-beginner/004-load-balancing/)), and roll out config changes gradually.
- **Logic creep:** "just one small rule in the gateway" repeated for two years gives you a monolith nobody owns. Review gateway changes like code.
- **BFF duplication:** two BFFs that both compute delivery fees will eventually disagree. Push shared logic down into a service.

**Drill:** extend worksheet section 2a with the real dependencies. Home screen calls (server time): profile 20 ms, addresses 15 ms, active order 25 ms, promotions 30 ms (all independent); restaurants 60 ms (needs the address); recommendations 40 ms (needs restaurants). Mobile RTT 150 ms, in-DC hop ~1 ms. Compute the screen latency for (a) sequential calls from the phone on a warm connection, (b) the phone parallelising where it can, (c) one BFF call. (d) Recommendations' p99 is 400 ms; what do you do?
*Check:* (a) 6 × 150 + 190 = **1,090 ms**. (b) 3 rounds: (150+30) + (150+60) + (150+40) = **580 ms**. (c) 150 + 30 + 60 + 40 + ~3 ≈ **283 ms**. (d) Make it optional with a ~50–100 ms budget and return the screen without it (or a cached/default list); its p99 must not become the home screen's p99.

---

## 5. Push: webhooks, SSE and WebSockets

### Long polling
The client sends a request; the server holds it open until there is news or ~30 s pass, then the client immediately asks again. It works through every proxy, which is why it is still a fallback, but each message costs a full request.

### Server-Sent Events
One long `GET` with `Content-Type: text/event-stream`. The browser's `EventSource` reconnects automatically and sends `Last-Event-ID`, so the server can resume:

```
id: 1042
event: order_status
data: {"order_id":"o_981","status":"courier_picked_up"}

```

One-way (server to client), plain HTTP, works with HTTP/2 multiplexing. Over HTTP/1.1, browsers cap connections per host (~6), so many open tabs can exhaust them. LLM token streaming commonly uses SSE.

### WebSockets
An HTTP/1.1 `Upgrade` turns the connection into a full-duplex message channel (RFC 6455). Use it when the client also sends frequent messages (chat, collaborative editing, games). Costs of long-lived, stateful connections, which apply to SSE too:
- **Load balancers** must support the upgrade and long connections; L4 balancing balances connections, not messages.
- **Idle timeouts** on proxies (often ~60 s by default) silently cut quiet connections. Send heartbeats.
- **Deploys** drop every connection on a node. Drain gradually and make clients reconnect with **jittered backoff**, or thousands reconnect in the same second (lesson [007](../007-rate-limiting/)).
- **Fan-out** across nodes: a status change produced on node A must reach a user connected to node B, usually via a pub/sub layer (Redis pub/sub, a broker).

### Webhooks
Your server POSTs events to a URL the partner registered. You don't control their endpoint, so design for it being slow, down or wrong:
- **Sign** each request: HMAC-SHA256 over a timestamp + body with a per-partner secret; the receiver verifies it and rejects old timestamps (replay protection).
- **Retry** with exponential backoff for hours or days; after that, disable the endpoint and alert the partner.
- **At-least-once**: include a unique event ID; receivers must deduplicate (lesson [011](../../3-advanced/011-design-a-payments-system/)).
- **No ordering guarantee** across retries. Either include a version or timestamp, or send **thin events** (`order.updated` + ID) and let the receiver fetch the current state.
- Receivers should answer `2xx` quickly and process asynchronously, or your timeouts trigger duplicate deliveries.
- Deliver from a queue with per-endpoint concurrency limits, so one slow partner can't block delivery to everyone else.

| Need | Choose |
|---|---|
| Notify another company's server | Webhooks |
| Live status/feed to a browser or app, client rarely talks back | SSE |
| Two-way, frequent, low-latency messages | WebSockets |
| Rare updates, simplest possible | Polling (with `ETag` / `304`) |

**Drill:** worksheet section 3 has **150,000** concurrent order-tracking screens and courier positions every **4 s**. (a) What request rate does polling every 4 s generate? (b) With SSE at ~20 KB of memory per connection and ~25,000 connections per node, how much memory and how many nodes do you need (add one node of headroom)? (c) A deploy restarts one node. How many reconnects per second hit the remaining nodes if clients reconnect within 1 s, and if they spread reconnects over 30 s?
*Check:* (a) 150,000 / 4 = **37,500 req/s**, most of them returning the same position. (b) ~**3 GB** in total; 6 nodes + 1 = **7**. (c) ~**25,000/s** in a 1 s spike vs ~**830/s** over 30 s. Your answer should mention heartbeats against idle timeouts and that the position should be pushed only when it has changed.

---

## Further reading
- [Azure Architecture Center: Gateway routing pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/gateway-routing)
- [Azure Architecture Center: Gateway offloading pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/gateway-offloading)
- [Azure Architecture Center: Backends for Frontends pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/backends-for-frontends)
- [microservices.io: API gateway / Backends for frontends](https://microservices.io/patterns/apigateway.html)
- [Martin Fowler: Tolerant Reader](https://martinfowler.com/bliki/TolerantReader.html)
- [GraphQL: Serving over HTTP](https://graphql.org/learn/serving-over-http/)
- [MDN: Using server-sent events](https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events/Using_server-sent_events)
- [Protobuf: updating a message type](https://protobuf.dev/programming-guides/proto3/#updating)

Back to [the lesson](README.md).
