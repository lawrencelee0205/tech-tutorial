# Worksheet: splitting a grocery delivery monolith

Prompt: *"Our online grocery service runs on one Django monolith. The board has read about microservices and the CTO wants a plan. Decide whether to split, what to extract, in what order, and how to migrate without an outage."*

Given when you ask:
- **4 product teams, ~40 engineers**: Catalog & Search, Checkout & Payments, Fulfilment (delivery slots, warehouse picking, drivers), Accounts & Growth
- One repo, one PostgreSQL database (~300 tables), deployed to Kubernetes as one Deployment
- **2 deploy trains per day**, each carrying ~15 merged changes; the pipeline takes **50 min**. About **1%** of changes cause a rollback of the whole train
- Card payments go through an external payment provider that tokenizes cards (no card numbers stored)
- Normal peak: **1,500 req/s**. Every evening at 17:00 a new day's delivery slots open and `/slots` gets an extra **4,000 req/s** for about 30 min
- A monolith pod: **2 vCPU, 4 GiB RAM**, handles ~**100 req/s** of mixed traffic or ~**200 req/s** of slot lookups, and takes **~3 min** to start
- Warehouse picking runs in a vendor **warehouse management system (WMS)** with a SOAP API, its own item codes and status codes like `ST07`
- Complaints: "we wait on other teams to deploy", "17:00 is a fire drill every day", "search reindexing makes checkout slow at night", "nobody dares touch `orders`"

## 1. Diagnose (5 min)
For each complaint, what is the real cause, and is it a code, process, scaling or ownership problem?

| Complaint | Real cause | Kind of problem | Does it need a separate service? |
|---|---|---|---|
| Waiting on other teams to deploy | | | |
| 17:00 fire drill | | | |
| Reindexing slows checkout | | | |
| Nobody touches `orders` | | | |

## 2. Estimates (5 min)
Chance that a train of 15 changes is rolled back:

If every change deployed on its own, how often would an unrelated team's change be blocked by someone else's bad one?

Pods needed at the 17:00 peak if the monolith serves everything (add one pod of headroom). Total RAM:

Pods and RAM if slot lookups ran in a separate service at ~200 req/s per pod with **512 MiB** each. What does extraction actually save, and what does it not save?

A naive split makes checkout call Catalog, Pricing, Accounts, Slots and Payments synchronously, each at 99.9% availability. Checkout availability, and roughly how much downtime per 30-day month?

## 3. Boundaries and order (7 min)
For each candidate, extract or keep in the monolith, and why. Then give an order.

| Candidate | Extract? | Reason | Order |
|---|---|---|---|
| Delivery slots | | | |
| Search indexing | | | |
| Payments | | | |
| Catalog | | | |
| Accounts | | | |
| `UserService`, `ProductService`, `OrderService` (one per noun) | | | |

What do you do to the monolith itself, before or alongside any extraction?

## 4. Data ownership (5 min)
`orders` is written by Checkout, its `status` is updated by Fulfilment (`picking`, `out_for_delivery`, `delivered`), read by Accounts for order history, and queried by Growth's nightly analytics.

Who owns which data after the split?

How does each other team get what it needs, without reading or writing the owner's tables?

## 5. Migration plan (6 min)
Step by step, how do you move delivery slots out of the monolith, from first commit to deleting the old code? Include where traffic is routed, how you roll back, and when the data moves.

Where does the anti-corruption layer go, and what does it translate?

## 6. Runtime plumbing (2 min)
Which of these do you need now, later, or never, for this company: service discovery, sidecar/service mesh, ambassador, external configuration store, backends for frontends, deployment stamps, geodes?
