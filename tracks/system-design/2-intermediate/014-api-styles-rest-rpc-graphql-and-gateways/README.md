# 014 · API styles: REST, RPC, GraphQL and gateways

> Track: `system-design` · Level: intermediate · Time: ~25 min

## Why it matters (2 min)
An API outlives the code behind it. Once a mobile app version or a partner integration depends on a field, you are stuck with it for months or years. The style you pick (REST, gRPC, GraphQL), where you put the gateway, and how you push events to clients decide how coupled your teams are, what you can cache, and how painful every future change will be. None of these is "best": the right answer depends on who the clients are, who controls them, and how fast each side changes. That is context a code generator doesn't have.

## Core concepts (8–10 min)

**The layer underneath.** Almost every API rides on **TCP** (reliable, ordered byte stream; a lost packet stalls everything behind it). **UDP** sends independent datagrams with no delivery or ordering guarantee; it suits DNS, voice, video and games, and it carries **QUIC**, which HTTP/3 runs on (lesson [003](../../1-beginner/003-client-server-and-http/)). You pick an API style on top of these, rarely the transport itself.

**Request/response styles:**

| | REST (HTTP + JSON) | RPC / gRPC | GraphQL |
|---|---|---|---|
| Model | Resources + HTTP methods | Procedures on a service (`GetOrder`) | One endpoint, client writes a typed query |
| Contract | OpenAPI (optional) | `.proto`, generated clients | Schema (required), introspection |
| Who shapes the response | Server | Server | **Client** picks fields |
| HTTP caching / CDN | **Yes**, for `GET` | No (POST over HTTP/2) | Not for `POST`; possible with persisted queries over `GET` |
| Evolution | Additive changes, `/v2` for breaking ones | Field numbers, `reserved`, package `v2` | Add fields, `@deprecated`, no versions |
| Typical fit | Public APIs, partners, CRUD | Internal service-to-service, streaming | Many UI screens over many entities |

gRPC details (framing, deadlines, status codes) are in backend [008 · gRPC basics](../../../backend/2-intermediate/008-grpc-basics/).

**The fetching trade-off.** A fixed REST endpoint either returns too much (**over-fetching**: 4 KB per item when the screen needs 300 B) or too little (**under-fetching**: one screen needs 6 calls, each a mobile round trip). GraphQL lets the client ask for exactly one tree, but moves the cost to the server: resolving `restaurants { rating }` naively calls the ratings service once per restaurant, the **N+1 problem**. Fix it with batching (**DataLoader**: collect the IDs during one tick, make one call), and protect the server with depth/complexity limits, because clients now write the queries.

**Gateways:**

```
 iOS / Android ──▶ Mobile BFF ──┐
 Web           ──▶ Web BFF    ──┼──▶ [ API gateway: TLS, auth, rate limits, routing ] ──▶ orders, menus,
 Partners      ────────────────────▶                                                     users, payments...
```
- **Gateway routing:** one public host, path-based routing to many services (`/orders/*` → orders).
- **Gateway aggregation:** one client call fans out to several services and merges the result, saving client round trips.
- **Gateway offloading:** cross-cutting work done once at the edge: TLS termination, token validation, rate limits ([007](../007-rate-limiting/)), CORS, compression, request logs.
- **Backend for frontend (BFF):** one thin aggregation layer per client type, owned by that client's team. Keeps mobile-specific shapes out of the core services. Risk: business logic creeps into the BFFs and is duplicated.

Keep the shared gateway **thin** (cross-cutting concerns only). A gateway full of business logic becomes a shared monolith every team must change.

**Push options** when the server has news:

| | Direction | Good for | Watch out |
|---|---|---|---|
| Polling | Client asks every *n* s | Simple, rare updates | Mostly empty responses |
| **Webhooks** | Server → partner's HTTP endpoint | Server-to-server events | Retries, signatures, duplicates, receiver downtime |
| **SSE** | Server → browser, one long HTTP response | Live feeds, status, LLM tokens | One-way; auto-reconnect with `Last-Event-ID` |
| **WebSockets** | Both ways, one upgraded connection | Chat, collaboration, games | Stateful connections: LB, deploys, idle timeouts |

## Hands-on (10–15 min)
Fill in `exercise/worksheet.md`, then compare with `solution/worksheet.md`.

## Check yourself
1. Why can a CDN cache `GET /restaurants/42` but not a GraphQL `POST` asking for the same data? Name one way to make the GraphQL query cacheable.
2. A GraphQL query returns 50 orders, and each `order.customer` resolver calls the user service. How many calls is that, what is the problem called, and what is the usual fix?
3. Customers want live order status in the app; restaurants want new orders delivered to their own servers. Which push option for each?

<details>
<summary>Answers</summary>

1. HTTP caches key on method + URL; a `GET` URL identifies the resource, while every GraphQL `POST` goes to `/graphql` with the query in the body, and shared caches don't cache `POST`. Use **persisted queries** sent as `GET` (`/graphql?id=<hash>&variables=...`), or cache at the client by object ID.
2. **51** calls (1 for the list + 50 lookups): the **N+1 problem**. Batch with a DataLoader so the 50 lookups become one `GetUsers(ids)` call (2 calls total), and cache within the request.
3. Customers: **SSE** (or WebSockets if the app also sends messages), one-way server-to-client over HTTP. Restaurants: **webhooks**, signed, retried with backoff, deduplicated by event ID on their side.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (choosing a style, the fetching trade-off and caching, evolution and versioning, gateways and BFFs, push options), each with a drill
- [Azure Architecture Center: Gateway aggregation pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/gateway-aggregation) (see also Gateway routing, Gateway offloading and Backends for Frontends in the same catalog)
- [Sam Newman: Backends For Frontends](https://samnewman.io/patterns/architectural/bff/)
- [GraphQL: Best practices (performance, caching, versioning)](https://graphql.org/learn/best-practices/)

## Next
→ [015 · Event-driven architecture](../../3-advanced/015-event-driven-architecture/)
