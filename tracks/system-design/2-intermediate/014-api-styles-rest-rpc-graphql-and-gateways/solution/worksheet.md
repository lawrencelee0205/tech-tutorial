# Worksheet: the API layer of a food-delivery platform (solution)

One reasonable design. The things to check in your own answer: did you choose per *client* rather than one style for everything, count round trips and downstream calls, and plan for clients you can't upgrade?

## 1. Pick a style per interface

| Interface | Style | Deciding reason |
|---|---|---|
| a) Orders → payments | **gRPC** | Internal, both sides deploy together; typed contract, deadlines that propagate, small payloads. REST is fine too if that's what the org already runs and monitors well. |
| b) Mobile app → backend | **REST via a mobile BFF** (or GraphQL) | One round trip per screen matters on 150 ms links; you can't upgrade old app versions, so the BFF absorbs backend changes. |
| c) Web app → backend | **REST via a web BFF** (or GraphQL) | Same as mobile, but web clients update on every page load, so evolution is easier. |
| d) POS vendors | **REST + OpenAPI**, plus **webhooks** for events | You don't control the vendors and they upgrade slowly; they expect `curl`, JSON, API keys or OAuth, and HTTP status codes. |
| e) Admin tool | **GraphQL** (or REST via an admin BFF) | Each screen joins many entities (order, customer, courier, payments); one internal team owns the only client. |
| f) Logistics → routing, streaming ETAs | **gRPC server streaming** | Internal and continuous; streaming is built in. |

More than one answer is acceptable for (a), (b), (c) and (e). A team that already runs GraphQL well should probably keep using it; a team that has never run it pays a learning cost (N+1, cost limits, error monitoring) before seeing benefits. Using one style everywhere "for consistency" is the weakest answer: the partner API and the internal calls have opposite needs.

## 2. The home screen
**a) Round trips.**
- Six sequential calls: 6 × 150 ms + 190 ms ≈ **1,090 ms** before the screen is complete.
- One BFF call: 150 ms + ~130 ms critical path + a few 1 ms hops ≈ **~285 ms**.
The phone could also parallelise independent calls (the deep dive works this out: ~580 ms), but dependencies (restaurants need the address; recommendations need restaurants) still force several mobile round trips, and the phone spends more radio time and battery.

**b) Over-fetching.**
- Per load: 30 × (4 KB − 0.3 KB) ≈ **111 KB** wasted.
- Per day: 3M users × 4 loads = **12M loads/day** × 111 KB ≈ **1.3 TB/day** of unnecessary payload (before compression; gzip or Brotli shrinks JSON several times, but the server still builds and serialises it, and the phone still parses it).
- Fixes: a screen-shaped BFF endpoint, sparse fieldsets (`?fields=`), or GraphQL.

**c) N+1.**
- Naive: 1 list call + 30 ratings + 30 ETAs = **61 downstream calls** per query → 61 × 2,000 = **~122,000 calls/s** at peak.
- With a **DataLoader** per service, per request: **3 calls** per query → **~6,000 calls/s**.
- It needs the ratings and logistics teams to offer batch endpoints (`GetRatings(ids)`, `GetEtas(ids, address)`). That is a cross-team API change; in a REST BFF you would need the same batch endpoints, so the problem isn't unique to GraphQL, but GraphQL makes it easy to hit by accident.
- Also add depth and cost limits, since GraphQL clients choose the query shape.

**d) Caching.**
- **Not cacheable at a CDN:** profile, addresses, active order, personal recommendations (user-specific; mark `private`).
- **Cacheable:** the restaurant list for an area (key it by a coarse location cell, not exact coordinates, e.g. `GET /home/restaurants?cell=u4pruy`, TTL ~30–60 s), restaurant details, menus, images. Delivery ETAs change quickly; give them a short TTL or fetch them separately.
- Choice of style: a REST BFF can split the screen into a cacheable `GET` and a private `GET`. GraphQL over `POST` can't use the CDN; you'd need persisted queries over `GET` (and to split shared and personal fields into separate queries) or rely on server-side caching. Either works; REST makes CDN caching the default instead of an extra project.

## 3. Live tracking
**a)** 150,000 / 4 s = **37,500 requests/s**. Most of an order's life (the restaurant preparing food, ~15–20 min) nothing visible changes; positions only change while a courier is moving. So expect a minority of responses to carry new information. Exact share is a guess; the point is that polling pays for every empty answer.

**b) SSE.** Updates flow one way, the browser's `EventSource` reconnects and resumes with `Last-Event-ID`, and it's plain HTTP through the gateway. WebSockets also work (and are reasonable if the screen later gains chat with the courier). Polling every 10–15 s with `ETag`/`304` is an acceptable first version if the team wants to ship quickly; say what it costs.

**c)** 40,000 / 4 s = **10,000 position updates/s**. Acceptable options:
- HTTPS `POST` of positions (batch a few points per request when the signal is bad), idempotent via a sequence number per courier. Simplest; works with every proxy.
- A persistent WebSocket or gRPC stream from the courier app: less overhead per update, but mobile networks drop connections constantly, so you still need reconnect and resend logic.
UDP is not worth it here: you'd rebuild reliability and pass through fewer networks. Whatever you choose, only push to customers when the position actually changed.

**d)** Every connection on a restarted node drops. Drain nodes gradually, have clients reconnect with **jittered backoff** (otherwise ~25,000 clients from one node reconnect in the same second), resume from `Last-Event-ID`, and send heartbeats so proxies with ~60 s idle timeouts don't cut quiet connections. Status changes produced on one node must reach clients on another: use pub/sub between the tracking nodes.

## 4. Restaurant notifications
**a)** 2M × 3 = **6M events/day** → 6M / 86,400 ≈ **~70/s** average → **~350/s** at dinner peak. Modest for the sender; the hard part is unreliable receivers, not volume.

**b) Delivery design.**
- Body: event ID (unique), type, created timestamp, order ID, a per-order **version** number, and either the order data or just the ID (thin event).
- Authenticity: header with an **HMAC-SHA256 signature** over timestamp + body, per-vendor secret, receivers reject timestamps older than ~5 minutes; support two secrets at once for rotation. HTTPS only.
- Delivery: from a queue, per-endpoint concurrency limits and timeouts (~5–10 s), retries with exponential backoff and jitter for a day or more; at-least-once, so receivers dedupe on event ID.
- **Endpoint down for 2 hours at dinner** is a business problem, not just a retry problem: a restaurant at ~30 orders/h would miss ~60 orders. After a few minutes of failures, alert the restaurant through another channel (tablet app, SMS, phone call) and consider pausing it in the customer app so new orders aren't accepted. Who decides the threshold is an operations question; write it down.

**c)** Receivers use the **version** (or timestamp) per order: if `order.cancelled` (version 3) arrives for an unknown order, store it as a tombstone and ignore the later, lower-version `order.created`. Easier still: send **thin events** and let the receiver `GET /v1/orders/{id}` for the current state, so order of arrival doesn't matter. Document that ordering is not guaranteed.

**d)** An **event feed** they poll: `GET /v1/events?after=<cursor>` (long polling optional), returning events in order with a cursor to resume from. It works behind NAT and firewalls because the vendor connects out. A persistent outbound WebSocket from the POS is another acceptable option, at the cost of running connection infrastructure for partners.

## 5. Gateway layout
```
 iOS / Android ──▶ mobile BFF ──┐
 Web           ──▶ web BFF    ──┤
 Admin tool (SSO) ▶ admin GraphQL/BFF ─┤
 POS vendors   ──────────────────┤
                                 ▼
      [ edge gateway: TLS, token validation, rate limits, routing, CORS ]
                                 ▼
      orders · menus · users · ratings · logistics · pricing · payments ...
```
(Many teams put the edge gateway in front of the BFFs instead; both orders work as long as TLS, auth and limits happen once, at the edge.)

| Responsibility | Where | Why |
|---|---|---|
| TLS termination | Edge gateway | Once, centrally; certificates in one place |
| Access-token validation | Edge gateway | Cross-cutting; the BFF may also run the mobile login/refresh flow |
| Per-partner rate limits | Edge gateway | Keyed by API key, before any service is touched (lesson 007) |
| Home-screen aggregation | Mobile/web BFF | Screen-shaped; owned by the client team |
| Delivery-fee calculation | Domain service (pricing) | Business rule; two BFFs computing it would diverge |
| "May this user cancel this order?" | Domain service (orders) | Only the owner of the data can decide; the gateway only knows *who* is asking |
| Adapting responses for old app versions | Mobile BFF | Keeps core services free of app-version logic |
| CORS | Edge gateway (or web BFF) | Only browsers need it |

The admin tool must not be reachable with customer tokens; give it its own route, SSO, and audit logging.

## 6. Evolving the API
**a)** Additive, then remove slowly:
1. BFF returns both `eta_minutes` and `eta: { min, max }`. Decide and document how `eta_minutes` is derived (e.g. `eta.max`, so old apps never promise too early).
2. New app versions read `eta`.
3. Track `eta_minutes` usage by app version. With 8% of users on versions older than 6 months, expect to serve it for many months.
4. Raise the **minimum supported version** when usage is low enough (a product decision: how many users are you willing to force to update?), then remove the field.
In GraphQL the same plan is: add `eta`, mark `etaMinutes @deprecated`, watch field usage, remove later.

**b)** Not automatically safe: POS software with an exhaustive `switch` on status may crash or drop the order. The docs should have said from day one: *"new enum values may be added; treat unknown values as X"*. Now: let vendors opt in (a capability flag or API version), and until they do, don't send `scheduled` orders to them, or map them to a status they know only if that's genuinely correct.

**c)** Not the same, and that's fine:
- **Partner API:** explicit versions (`/v1`, additive changes only within it; a new major version rarely, with a long sunset, `Deprecation`/`Sunset` headers and direct contact). Date-based versioning is a strong alternative if you can invest in it.
- **Mobile BFF:** no public versions; additive changes, per-app-version adaptation in the BFF, and the minimum-version gate. You own the client, so you can coordinate.
The difference follows from who controls the client and how fast it can change.
