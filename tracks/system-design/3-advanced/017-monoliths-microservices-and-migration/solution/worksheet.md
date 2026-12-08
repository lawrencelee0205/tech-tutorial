# Worksheet: splitting a grocery delivery monolith (solution)

One reasonable plan. The things to check in your own answer: did you separate problems a service would fix from problems it would only move, choose boundaries by team and need rather than by noun, give every piece of data exactly one owner, and keep a rollback path at every step of the migration?

## 1. Diagnose

| Complaint | Real cause | Kind of problem | Does it need a separate service? |
|---|---|---|---|
| Waiting on other teams to deploy | Large batches (15 changes per train), a slow pipeline, whole-train rollbacks | Process (release engineering) | **No, not first.** Faster tests, smaller and more frequent deploys, feature flags and a merge queue fix most of it. Independent services help later for teams with clean boundaries |
| 17:00 fire drill | One endpoint with a daily 30-minute spike to nearly 4× normal peak, served by heavy pods that start slowly | Scaling | **Possibly.** Caching slot availability may be enough on its own (section 2). If not, slots is the best extraction candidate |
| Reindexing slows checkout | A batch job sharing CPU and the database with user traffic | Resource isolation | **No new service needed.** Run indexing as a separate Deployment (same code, different entry point) against a read replica, with its own resource limits |
| Nobody touches `orders` | Many modules write one table; no owner, no tests around the state rules | Ownership | **No, but it blocks every split.** Assign an owner and an API in the monolith first (section 4) |

The pattern to notice: of four complaints, only one is a scaling problem that a service might solve. The board asked for microservices; the problems ask for release engineering, workload isolation and ownership. Say so explicitly.

## 2. Estimates
- **Train rollback chance:** 1 − 0.99^15 ≈ 1 − 0.86 = **~14% per train**. With 2 trains a day, about one day in four loses a train, and each rollback delays ~14 innocent changes by half a day or more.
- **Deploying changes one at a time:** a bad change blocks only itself (1%); other teams are unaffected. Note this does *not* require microservices: a monolith that deploys each change separately gets the same isolation. But ~30 changes/day × 50 min = 25 h of pipeline, more than a working day, so the pipeline has to get much faster (e.g. under 15 min) or deploy small batches through a merge queue.
- **17:00 peak, monolith only:** 1,500 / 100 = 15 pods + 4,000 / 200 = 20 pods = 35, +1 headroom = **36 pods**, 72 vCPU and **144 GiB RAM**.
- **With a slots service:** monolith 15 + 1 = 16 pods (32 vCPU, 64 GiB); slots 4,000 / 200 = 20 + 1 = 21 pods × 512 MiB ≈ 10.5 GiB. Total ≈ **75 GiB, about half the RAM**.
  - What it saves: memory (each monolith copy carries all 300 tables' worth of code and caches) and **startup time** (seconds instead of 3 min), so autoscaling can follow the spike instead of pre-scaling by schedule.
  - What it doesn't save: **CPU**. The slot lookups do the same work in either place, so ~40 vCPU are needed for them either way.
  - Alternative that may beat both: slot availability is the same for everyone in a postcode area and can be a few seconds stale. A 2–5 s cache (edge or Redis) could cut the 4,000 req/s to a small fraction. Try this before extracting; it's days of work, not months.
- **Naive synchronous split:** 0.999^5 ≈ **99.5%** for checkout, about **3.6 h of downtime per 30-day month** (0.5% × 720 h) against ~43 min for a single 99.9% dependency. Each hop also adds network latency and its own p99 tail. Fixes: fewer synchronous dependencies on the critical path (local copies of catalog and price data via events, lesson [015](../../015-event-driven-architecture/)), timeouts and fallbacks.

## 3. Boundaries and order

| Candidate | Extract? | Reason | Order |
|---|---|---|---|
| Delivery slots | **Yes, if caching isn't enough** | Owned by one team (Fulfilment), very different load shape, read-mostly, a clear seam | 2 |
| Search indexing | No (separate Deployment of the same codebase) | Needs workload isolation, not independent ownership or deploys | 1 (cheap) |
| Payments | Later, maybe | Already isolated from card data by the payment provider; the main gain would be audit scope and a stricter release process. Worth it once checkout's boundary is clean | 3 or never |
| Catalog | Keep | Read-heavy but scales fine with caching and read replicas; extracting it would put a network call into every page | Keep |
| Accounts | Keep | Touched by everything (auth, profiles); extracting it early makes it a dependency of every request | Keep |
| One service per noun | **No** | Every feature crosses all of them: chatty calls and lock-step deploys, the definition of a distributed monolith | Never |

**Before or alongside any extraction, fix the monolith itself:** make it a **modular monolith**. One top-level module per team, a `CODEOWNERS` file, an import-linting rule so modules only call each other's public interfaces, table ownership per module, and a faster pipeline with feature flags. This is what makes a later extraction a move rather than an excavation.

Acceptable variations: extracting checkout and payments first is defensible if the company has a regulatory driver or plans a second payment provider. Doing no extraction this year is also a valid answer, if caching fixes 17:00 and continuous deploys fix the trains. What isn't defensible is extracting without first giving the module an owner and a clean interface.

## 4. Data ownership
- **Checkout owns orders** (order placement, lines, prices paid, payment reference). It is the only writer of `orders`.
- **Fulfilment owns fulfilment**: a `shipments` (or `fulfilments`) table keyed by `order_id`, with the picking and delivery status. The `status` column that Fulfilment used to update in `orders` moves here.
- How others get what they need:
  - Fulfilment learns about new orders from an `OrderPlaced` event (published with a transactional outbox, lesson [005](../../../2-intermediate/005-queues-and-async-processing/)) and keeps its own copy of what it needs (lines, address, slot).
  - Checkout and Accounts learn about delivery progress from `ShipmentStatusChanged` events, or call Fulfilment's API when they need the current value.
  - Accounts' order history becomes a read model built from both event streams, or an API composition of Checkout + Fulfilment (simpler, but two calls per page).
  - Growth's analytics reads from the data warehouse, fed by change data capture or the events, never from production tables.
- Inside the monolith, do this split first: two tables, two modules, events in-process. Extraction later is then mostly a deployment change.

## 5. Migration plan
Strangler fig for delivery slots:
1. **Seam inside the monolith.** Move all slot logic behind one module interface; nothing else touches slot tables directly. Add contract tests for the `/slots` API.
2. **Build the service** with its own database (empty) and the same API. Deploy it dark.
3. **Data, reads first.** Copy slot data into the new database continuously (change data capture or the monolith publishing events). The monolith is still the **only writer**.
4. **Shadow traffic.** The edge router (API gateway or ingress, lesson [014](../../../2-intermediate/014-api-styles-rest-rpc-graphql-and-gateways/)) mirrors a copy of `GET /slots` requests to the service; compare responses offline.
5. **Shift reads** at the edge: 1% → 10% → 50% → 100% of `GET /slots`, watching error rate and latency. Rollback is a routing change, seconds not deploys.
6. **Flip write ownership.** Booking a slot moves to the service in one planned step: the service becomes the only writer and the monolith reads through its API or events. This is the risky step: rehearse it, keep a reverse sync ready for a short window, and never have two writers.
7. **Delete** the slot code and tables from the monolith. A migration isn't done until the old path is gone.

**Anti-corruption layer:** inside Fulfilment, between its domain and the vendor WMS. It translates item codes ↔ product IDs, `ST07`-style codes ↔ `picking`/`packed`/`shortage`, SOAP ↔ the service's own types, and absorbs the vendor's quirks (retries, batch windows). Only the ACL knows the WMS exists, so replacing the vendor later changes one component. It can run as a module in the service or as an **ambassador**-style adapter; the point is the translation, not the deployment shape.

## 6. Runtime plumbing
- **Service discovery: now, and already there.** Kubernetes Services and DNS are enough for a handful of services; no separate registry.
- **External configuration store: now.** Feature flags and traffic percentages for the migration, changed without a deploy, with an audit log.
- **Sidecar / service mesh: later, if ever.** Worth it with many services and a need for mTLS everywhere, uniform retries and traffic metrics. With two or three services, a shared client library and the ingress cover it. A mesh is a platform team's product, not a side task.
- **Ambassador: maybe** for the WMS integration (section 5).
- **Backends for frontends: when the mobile app and web genuinely diverge**; that is a client concern, independent of the split (lesson 014).
- **Deployment stamps: later**, if the company expands to new countries with data residency rules, or wants to limit the blast radius per region.
- **Geodes: no.** Grocery delivery is inherently regional; active-active global data adds cost and conflict handling for no user benefit.
