# 017 · Deep dive: Monoliths, microservices and migration

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small design or estimation task that extends `exercise/worksheet.md` (the grocery delivery monolith). Write your answer on paper or under a "Drills" heading in your copy of the worksheet, then check it against the criteria given with the drill (expected numbers are included where there is one right answer).

All latency, availability and resource figures below are approximate, order-of-magnitude values. Measure your own system before relying on them.

Contents:
1. [The three shapes and what they cost](#1-the-three-shapes-and-what-they-cost)
2. [Drawing boundaries and Conway's law](#2-drawing-boundaries-and-conways-law)
3. [Data ownership and the distributed monolith](#3-data-ownership-and-the-distributed-monolith)
4. [Runtime building blocks](#4-runtime-building-blocks)
5. [Scaling units: stamps and geodes](#5-scaling-units-stamps-and-geodes)
6. [Migrating: strangler fig and anti-corruption layer](#6-migrating-strangler-fig-and-anti-corruption-layer)

---

## 1. The three shapes and what they cost

### What a network hop really costs
Moving a function call into another service changes its properties, not just its location:

| | In-process call | Call to another service |
|---|---|---|
| Latency | Nanoseconds to microseconds | ~0.5–2 ms in one zone, plus serialisation; a long p99 tail |
| Failure modes | Exceptions | Timeouts, partial failure, unknown outcome, retries, duplicates |
| Transactions | One database transaction | None across services: sagas, outbox, compensation (lesson [015](../015-event-driven-architecture/)) |
| Refactoring | IDE rename, one commit | Versioned API, two deploys, a deprecation period |
| Debugging | One stack trace | Distributed tracing, correlated logs |

### What a modular monolith needs to stay modular
A modular monolith is only modular if the boundaries are enforced by tooling, not good intentions:
- **One top-level module per capability**, each with a small public interface; everything else is internal. Go's `internal/` packages, Java modules or ArchUnit tests, Spring Modulith, Python's `import-linter` and Shopify's `packwerk` (Ruby) all do this.
- **Table ownership**: each table belongs to one module, and other modules go through its interface. Enforce it with a check in CI that greps queries, or with separate database schemas and grants per module.
- **Code owners** per module, so the owning team reviews every change to it.
- **In-process events** between modules for "something happened" notifications, so the call graph stays one-directional.

Done well, extracting a module later is mostly a deployment change: the interface becomes an API, the in-process events become broker messages.

### The operational bill
Microservices need, at minimum: a deploy pipeline per service, central logs and metrics, distributed tracing, API versioning rules, on-call ownership per service, and a way to run the system locally or in a shared test environment. Martin Fowler's "microservice prerequisites" list (rapid provisioning, basic monitoring, rapid deployment) is a good test: if you can't do those for one service, you can't do them for twenty.

**Drill:** the naive split from worksheet section 2 again, now for latency. (a) The product page calls 10 services **in parallel**, and each has a p99 of 50 ms, independently. What fraction of page loads wait more than 50 ms for at least one of them? (b) Checkout calls 5 services **in series**, each adding ~2 ms of network and serialisation overhead at p50. What does the split add to checkout's p50? (c) Which design change helps (a), and which helps (b)?
*Check:* (a) 1 − 0.99^10 ≈ **9.6%** of page loads hit at least one p99 tail. (b) ~**10 ms**. (c) For (a): fewer dependencies per page, tight timeouts with fallbacks, hedged requests for idempotent reads, or local read models. For (b): parallelise independent calls, or remove calls from the critical path with local copies fed by events. Your answer should note that the monolith paid neither cost.

---

## 2. Drawing boundaries and Conway's law

### Nouns versus capabilities
| Split by noun | Split by capability (bounded context) |
|---|---|
| `ProductService`, `OrderService`, `CustomerService` | Catalog, Checkout, Fulfilment, Accounts |
| Every feature touches several services | Most features stay inside one |
| "Product" means one shared model for everyone | Each context has its own model: Catalog's product has descriptions and images, Fulfilment's has weight, temperature zone and shelf location |
| Shared database tables are tempting | Each context owns its data |

A **bounded context** (from domain-driven design) is a part of the business where a word has one consistent meaning. "Order" in Checkout (what was bought, at what price) is not "order" in Fulfilment (what to pick, pack and deliver, by when). Different meanings are a strong hint of a boundary.

### Conway's law, used on purpose
Melvin Conway observed (1968) that organisations design systems that mirror their communication structure. Two practical consequences:
- A service owned by two teams becomes a negotiation on every change. A team that owns parts of five services has five coordination problems. Aim for **one owning team per service**; one team may own several.
- The **inverse Conway manoeuvre**: shape teams around the architecture you want, and the architecture tends to follow. Moving `pricing` to the team that owns Catalog can be more effective than any refactoring.

### Evidence, not opinion
Before drawing boundaries, look at what actually changes together:
- **Change coupling** from version control: which directories appear together in the same pull requests? High co-change means one boundary, regardless of what the folder names say.
- **Runtime call graphs** from tracing: which modules call each other per request, and how often?
- **Team ownership**: who reviews and gets paged for each part?

A good boundary has low co-change across it, few calls across it per user request, and one owning team on each side.

**Drill:** over the last quarter, the monolith's history shows: `slots/` changed in **120** PRs, **6** of which also touched `checkout/`; `pricing/` changed in **80** PRs, **60** of which also touched `catalog/`; `pricing/` is owned by the Checkout & Payments team. (a) Compute the co-change rate for each pair. (b) Which is a good extraction boundary? (c) What does the pricing data suggest, and is the fix technical or organisational?
*Check:* (a) slots–checkout **5%**, pricing–catalog **75%**. (b) Slots: changes rarely cross into checkout. (c) Pricing belongs with Catalog: it should be in the same module and owned by the Catalog team. The fix is mainly **organisational** (move ownership, an inverse Conway step), then merge the modules. Extracting pricing as its own service would create a chatty, lock-step pair.

---

## 3. Data ownership and the distributed monolith

### Levels of data separation
| Level | How | Isolation | Cost |
|---|---|---|---|
| Shared tables | Everyone reads and writes everything | None | Free now, very expensive later |
| Private tables, one database | Ownership by convention or grants | Logical | Low; the right start for a modular monolith |
| Schema per service, one server | Separate schemas and users | Logical plus permissions; shared capacity | Low; noisy neighbours still possible |
| **Database per service** | Separate database instances | Full: schema, scaling, failure | One more thing to operate, back up and monitor per service |

The rule that matters at every level: **one writer per piece of data**, and nobody else reads its tables directly.

### Getting data you don't own
| Need | Pattern | Trade-off |
|---|---|---|
| Current value, occasionally | Call the owner's API | Simple; adds a runtime dependency and latency |
| A page combining several owners | **API composition** | Several calls per page; watch for N+1 calls |
| Frequent reads of another team's data | **Local read model** fed by events | Fast and independent; eventually consistent; you maintain a copy |
| A business process across services | **Saga** with compensating steps (lesson [015](../015-event-driven-architecture/)) | No cross-service transaction; every step needs an undo |
| Analytics and reporting | Change data capture into a warehouse | Production schemas can change without breaking reports, if the pipeline maps them |

### Distributed monolith checklist
You have one if several of these are true:
- Two services write the same table, or read each other's tables
- Services must be deployed together, in a fixed order
- A "shared" library contains domain logic and every service must upgrade it at once
- One user request makes long synchronous call chains, and an outage anywhere is an outage everywhere
- A change to one business rule needs pull requests in three repos

The fix is rarely "more services". It is usually fewer, larger services with clear owners, or merging back into a modular monolith.

**Drill:** after the worksheet's split, Accounts shows an order history page with the **20** most recent orders. Order data comes from Checkout and delivery status from Fulfilment, each call taking ~2 ms. (a) A naive implementation fetches the order list, then calls Fulfilment once per order, in series. How many calls and roughly how much time? (b) With a batch endpoint (`GET /shipments?order_ids=...`)? (c) With a local read model in Accounts? (d) What does (c) cost you?
*Check:* (a) **21 calls, ~42 ms**. (b) **2 calls, ~4 ms** (sequential, because the second call needs the order IDs from the first). (c) **0 remote calls** at read time. (d) Eventual consistency (status can lag by seconds), a consumer to run and monitor, storage for the copy, and a backfill and replay plan for when the events or the model change.

---

## 4. Runtime building blocks

### Service discovery
| Style | How | Examples |
|---|---|---|
| **Server-side** | The client calls a stable name or virtual IP; a load balancer or proxy picks an instance | Kubernetes Service + DNS (`http://slots.fulfilment.svc.cluster.local`), a cloud load balancer |
| **Client-side** | The client fetches the instance list from a registry and balances itself | Consul, Eureka, gRPC client-side load balancing |

On Kubernetes, server-side discovery via Services and DNS is the default and usually enough (infra lesson [005](../../../infra/2-intermediate/005-kubernetes-basics-on-kind/)). Only **Ready** pods are in a Service's endpoints, so readiness probes are part of discovery. Client-side balancing matters for long-lived gRPC connections, for the reason in lesson [004](../../1-beginner/004-load-balancing/).

### Sidecar, ambassador and service mesh
- **Sidecar**: a helper container deployed with each instance, sharing its lifecycle and network: a proxy, a log shipper, a secrets agent. It lets you add a capability to services written in any language without changing their code.
- **Ambassador**: a sidecar (or local proxy) dedicated to **outbound** calls, handling retries, circuit breaking, authentication and protocol translation towards an external or legacy service.
- **Service mesh**: a sidecar proxy (commonly Envoy) next to every instance, managed centrally: mTLS between services, retries and timeouts as configuration, traffic splitting, per-call metrics. Istio and Linkerd are well-known meshes; some meshes (for example Istio's ambient mode) now offer a mode without per-pod sidecars to reduce the overhead.

A mesh moves complexity from application code into the platform. It's worth it with many services and a platform team to run it; with three services it's mostly overhead.

### External configuration store
Keep configuration and feature flags outside the build artifact, in one place, versioned and audited: a config service, a key-value store, or Kubernetes ConfigMaps managed from Git. Rules: secrets go in a secret manager, not the config store; every change is logged with who and why; services cache config and keep working if the store is down; risky flags (traffic percentages during a migration) have an owner and an expiry date.

### Compute resource consolidation
The opposite pressure to splitting: many small workloads each with their own pods waste reserved capacity. Consolidate similar, low-traffic workloads (cron jobs, small consumers, internal tools) into one deployable unit or one shared worker pool, as long as they have the same owner, scaling profile and failure tolerance.

**Drill:** (a) A company with **60 services × 4 pods** adds a sidecar mesh. Each sidecar reserves roughly **50 MiB** of memory and **0.05 vCPU** (approximate; it varies widely by mesh and configuration). What does the mesh reserve in total? (b) The same for the worksheet company with **3 services × 4 pods**. (c) Separately, **30** small cron jobs each run as a Deployment requesting **0.25 vCPU** all day, but are busy for a few minutes per hour. How much CPU do they reserve, and what does consolidating them into one worker pool of 2 pods with 1 vCPU each save?
*Check:* (a) 240 sidecars → ~**12 GiB** and ~**12 vCPU**, plus a proxy hop on each side of every call. (b) 12 sidecars → ~0.6 GiB, 0.6 vCPU: cheap in resources, but the operational cost of running a mesh is the same. (c) **7.5 vCPU** reserved vs **2 vCPU**, saving ~5.5 vCPU. Your answer should note the consolidation condition: one owner and similar failure tolerance, or one bad job takes down the others.

---

## 5. Scaling units: stamps and geodes

### Deployment stamps
A **stamp** (also called a scale unit or cell) is a complete copy of the stack: services, databases, caches, serving a subset of tenants or a region. A thin global layer routes each tenant to its stamp.
```
                    ┌──▶ [ stamp EU-1: app + DB + cache ]  tenants 1–250
[ global router ] ──┼──▶ [ stamp EU-2: app + DB + cache ]  tenants 251–500
 (tenant → stamp)   └──▶ [ stamp US-1: app + DB + cache ]  tenants 501–700
```
- **Pros:** scale by adding stamps instead of re-architecting; failures and bad deploys hit one stamp (blast radius); data residency by placing stamps per region; deploys roll out stamp by stamp, with a canary stamp first.
- **Cons:** a fixed cost per stamp; cross-tenant features (global search, admin reports) need a separate layer; moving a tenant between stamps is a data migration; the global router and tenant directory are a critical dependency.

Stamps work with a monolith too: many SaaS companies run a modular monolith per stamp. Stamps answer "how big can one copy get", microservices answer "how many teams can work on one copy".

### Geodes
In a **geode** design, every regional deployment can serve any request for any user, and data is replicated globally (multi-master, typically with a globally distributed database). Users get routed to the nearest healthy region. It gives low latency worldwide and survives a region loss, at the price of conflict handling, global replication cost and weaker consistency (lesson [006](../../2-intermediate/006-consistency-vs-availability/)). Most systems don't need it; stamps with a home region per tenant are simpler.

**Drill:** a B2B version of the grocery platform serves **2,000** shop tenants. Load tests show one stamp handles **300** tenants, and you want to run stamps at **at most 80%** of that. (a) How many stamps? (b) What fraction of tenants does one failed stamp affect? (c) A release goes to a canary stamp first, then the rest in two waves. What fraction of tenants can a bad release reach before the canary is evaluated? (d) Name one feature that becomes harder with stamps.
*Check:* (a) 300 × 0.8 = 240 tenants per stamp → 2,000 / 240 ≈ 8.3 → **9 stamps**. (b) ~**1/9 ≈ 11%**. (c) ~**11%** (one stamp). (d) Any of: cross-tenant reporting, global search, a tenant outgrowing its stamp, moving tenants between stamps.

---

## 6. Migrating: strangler fig and anti-corruption layer

### Why not a rewrite
A big-bang rewrite stops feature work for months, must reproduce years of undocumented behaviour, and delivers all its risk on one day. The **strangler fig** (named by Martin Fowler after a vine that grows around a tree) replaces the old system one capability at a time, with production traffic proving each step.

### The loop, per capability
1. **Find the seam** inside the monolith and put the capability behind one interface.
2. **Route at the edge**: a gateway, ingress or proxy that can send a path, a percentage, or a set of users to either implementation.
3. **Build and shadow**: the new service receives mirrored traffic; compare results without affecting users.
4. **Shift reads, then writes**, gradually, with a one-step rollback (a routing change or a flag in the configuration store).
5. **Move data ownership**: exactly one writer at all times. Copy data with change data capture or events while the old side writes; flip the writer in one planned, rehearsed step.
6. **Delete the old path.** Count a capability as migrated only when its old code and tables are gone.

### Dual writes, again
"Write to both databases during the migration" sounds safe and isn't: a crash between the two writes leaves them inconsistent, and with no single source of truth you can't tell which is right. Prefer one writer plus replication (CDC or the outbox from lesson [005](../../2-intermediate/005-queues-and-async-processing/)), and a reconciliation job comparing both sides until the old one is gone.

### Anti-corruption layer
An **ACL** is a translation layer at the boundary with a system whose model you don't want: a legacy monolith, a vendor, an acquired company's platform. It maps identifiers, codes, units and semantics into your model, and hides the other system's protocol and quirks. Without it, the new service starts speaking the old system's language (`ST07`, legacy item codes, nullable everything), and you've migrated the code but kept the coupling. The ACL can be a module, a separate adapter service, or an ambassador; keep it owned by the team that consumes the legacy system.

**Drill:** plan the shadow and ramp for the worksheet's slots migration. (a) Mirroring **all** `GET /slots` traffic at the 17:00 peak sends how many extra requests per second to the new service, and what's a safer start? (b) The ramp goes 1% → 10% → 50% → 100%, each step held for one full 17:00 peak. How many days does it take, and what's the request rate on the new service at the 10% step during the peak? (c) For each of: reads at 50%, write ownership flipped, old code deleted, how do you roll back?
*Check:* (a) **4,000 req/s** extra at peak (plus the normal share of slot traffic); start by mirroring 5–10% (~200–400 req/s) or mirroring outside the peak. (b) **4 days** (one peak per step); ~**400 req/s** at 10%. (c) Reads at 50%: change the routing weight back to 0%, seconds. Write ownership flipped: needs the reverse sync prepared in advance, so the monolith's tables are current and it can become the writer again; keep it for a defined window. Old code deleted: roll back by redeploying an earlier monolith version plus restoring data, so delete only after the window has passed without incident.

---

## Further reading
- [Martin Fowler: Microservices](https://martinfowler.com/articles/microservices.html)
- [Martin Fowler: Strangler Fig Application](https://martinfowler.com/bliki/StranglerFigApplication.html)
- [Martin Fowler: Conway's Law](https://martinfowler.com/bliki/ConwaysLaw.html)
- [microservices.io: Microservice architecture pattern language](https://microservices.io/patterns/microservices.html)
- [Azure Architecture Center: Anti-corruption Layer pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/anti-corruption-layer)
- [Azure Architecture Center: Sidecar pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/sidecar)
- [Azure Architecture Center: Ambassador pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/ambassador)
- [Azure Architecture Center: Deployment Stamps pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/deployment-stamp)
- [Azure Architecture Center: Geode pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/geodes)
- Martin Kleppmann, *Designing Data-Intensive Applications* (O'Reilly), chapters on replication and derived data

Back to [the lesson](README.md).
