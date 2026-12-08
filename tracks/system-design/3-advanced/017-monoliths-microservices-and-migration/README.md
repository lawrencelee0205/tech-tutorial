# 017 · Monoliths, microservices and migration

> Track: `system-design` · Level: advanced · Time: ~35–40 min

## Why it matters (2 min)
"Should we move to microservices?" is one of the most expensive questions a team can answer wrongly. Split too early or along the wrong lines and you get a **distributed monolith**: every change still touches five services, but now with network calls, partial failures and five pipelines. Never split and four teams queue behind one deploy train. The right answer depends on how many teams you have, what actually hurts, and how much operational maturity you can afford, which is organisational judgment that no template or code generator knows.

## Core concepts (8–10 min)

**Three shapes, one anti-pattern:**

| Shape | Deploy unit | Data | Good when | Main cost |
|---|---|---|---|---|
| Monolith (unstructured) | One | One shared schema | Small team, early product | Coupling grows silently; "big ball of mud" |
| **Modular monolith** | One | One DB, tables owned per module | **The default**: one to a few teams | Boundaries need enforcing (lint rules, code owners) |
| Microservices | One per service | **Database per service** | Many teams that need independent deploy and scale | Network failures, distributed data, platform work |
| Distributed monolith | Many, but deployed together | Shared tables across services | Never | Costs of both, benefits of neither |

**Split by ownership and need, not by nouns.** A service per entity (`UserService`, `ProductService`, `OrderService`) gives chatty calls and changes that cross every service. Good reasons to extract a module: a **team** needs to own and deploy it independently; it needs to **scale** very differently (a 20× evening peak); it needs **fault or security isolation** (PCI scope, a crash-prone image processor); it has a different **release cadence or runtime**. "The code is messy" is a reason to refactor, not to add a network hop.

**Conway's law:** systems mirror the communication structure of the organisation that builds them. Service boundaries that cut across team boundaries create coordination on every change. Draw services around teams and business capabilities (bounded contexts), or change the teams first.

**Data ownership.** Each service owns its data; others read it through its API, its events (lesson [015](../015-event-driven-architecture/)) or a copy they maintain. Two services writing the same table is the clearest sign of a distributed monolith. Others: lock-step deploys, a shared "common" library holding domain logic, and synchronous call chains where one slow service stalls everything (five services at 99.9% in series give ~99.5%).

**Runtime building blocks** (roadmap.sh's cloud design patterns):

| Pattern | What it is |
|---|---|
| **Service discovery** | Find healthy instances by name. Kubernetes gives DNS-based discovery for free ([infra 005](../../../infra/2-intermediate/005-kubernetes-basics-on-kind/)); load balancing as in [004](../../1-beginner/004-load-balancing/) |
| **Sidecar** | A helper process next to each instance (proxy, log shipper, mTLS); a service mesh is a fleet of these |
| **Ambassador** | A sidecar that handles *outbound* calls: retries, timeouts, auth to a legacy or external system |
| **External configuration store** | Config and feature flags outside the build, shared and changeable without redeploys |
| **Backends for frontends** | One API per client type; see [014](../../2-intermediate/014-api-styles-rest-rpc-graphql-and-gateways/) |
| **Compute resource consolidation** | Pack small, similar workloads into one unit to cut overhead (the opposite pressure to splitting) |
| **Deployment stamps** | Copy the whole stack per tenant group or region; scale by adding stamps |
| **Geodes** | Every regional node serves any request (active-active), with globally replicated data |

**Migrating: strangler fig + anti-corruption layer.** Don't rewrite. Put a router at the edge, move one capability at a time, and shift traffic gradually with a rollback switch:
```
                     ┌──── /slots/*  (5% → 100%) ───▶ [ slots service ] ─▶ [ ACL ] ─▶ legacy WMS
clients ─▶ [ edge router ]                                     │ own DB
                     └──── everything else ──────────▶ [ monolith ] (shrinks over time)
```
The **anti-corruption layer (ACL)** translates between the new model and a legacy one (codes, IDs, odd semantics) at the seam, so the old system's model doesn't leak into the new one. Move the **data ownership** last and deliberately: reads first, then writes, with one owner at every moment.

## Hands-on (25–30 min)
Work through `exercise/worksheet.md`, then compare with `solution/worksheet.md`.

## Check yourself
1. Your monolith's deploy pipeline takes 3 hours and one bad change blocks everyone. Is that, on its own, a reason to adopt microservices?
2. Orders and Fulfilment are separate services, but both update the `orders.status` column. What is wrong, and how do you fix it?
3. Why route at the edge during a strangler fig migration instead of having the monolith call the new service?

<details>
<summary>Answers</summary>

1. Not on its own. Fix the pipeline first: faster tests, smaller and more frequent deploys, feature flags, module boundaries. Microservices help when *teams* need independent deploys and the boundaries are already clean; otherwise you split the pain across many pipelines.
2. Two writers to one table: a distributed monolith. Neither team can change the schema or the state rules alone. Give one service ownership (e.g. Fulfilment owns shipment status in its own table) and have the other react to events or call its API.
3. The edge router can shift traffic gradually (by percentage, user or path), roll back instantly, and eventually remove the monolith from the path. Routing through the monolith keeps it on the hot path and adds a hop. Calls from the monolith into the new service are fine for internal steps, but the user-facing switch belongs at the edge.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (the three shapes and their costs, drawing boundaries and Conway's law, data ownership and the distributed monolith, runtime building blocks, stamps and geodes, migrating with strangler fig and an ACL), each with a drill
- [Martin Fowler: MonolithFirst](https://martinfowler.com/bliki/MonolithFirst.html)
- [Azure Architecture Center: Strangler Fig pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/strangler-fig)
- [microservices.io: Database per service](https://microservices.io/patterns/data/database-per-service.html)

## Next
→ [018 · Resilience and performance antipatterns](../018-resilience-and-performance-antipatterns/)
