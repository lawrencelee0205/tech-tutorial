# 012 · Deep dive: Cost-aware design

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small function you add to `exercise/cost.py` (finish the lesson first). Run the drill's `python3 -c` command from the lesson folder, and keep `./check.sh` passing: the drills add functions and never change `main`. All prices come from the illustrative `data/prices.json`, so nothing touches a cloud account.

Contents:
1. [Unit economics](#1-unit-economics)
2. [Right-sizing compute](#2-right-sizing-compute)
3. [Spot and preemptible capacity](#3-spot-and-preemptible-capacity)
4. [Commitments: savings plans and reservations](#4-commitments-savings-plans-and-reservations)
5. [Storage tiering and lifecycle rules](#5-storage-tiering-and-lifecycle-rules)
6. [Network: egress, CDN and cross-zone traffic](#6-network-egress-cdn-and-cross-zone-traffic)
7. [Deleting idle resources](#7-deleting-idle-resources)
8. [Process: tags, budgets and cost in design docs](#8-process-tags-budgets-and-cost-in-design-docs)

---

## 1. Unit economics

### Why the total is the wrong number
A bill on its own says nothing about efficiency. A 30% bigger bill is good news if traffic grew 50%, and bad news if traffic was flat. Divide by a unit the business cares about:

| Unit | Good for |
|---|---|
| cost per 1M requests | APIs, shared platforms |
| cost per active user (monthly) | consumer products |
| cost per order / transaction | e-commerce, payments |
| cost per GB processed or stored | data pipelines, storage products |
| cost per tenant | B2B SaaS pricing and margins |

Pick one or two, put them on a dashboard next to latency and errors, and alert on a sustained rise, the same way you would for a latency regression.

### Fixed and variable costs
Some costs barely move with traffic (a minimum fleet, a control plane, a support plan). Others scale almost linearly (egress, per-request services, storage of user data). So cost per unit usually **falls** as traffic grows, until a variable line item dominates. That is why the lesson's model has a different `per_1M_requests` for baseline and optimised: the fixed-ish compute share shrinks.

Two related numbers worth knowing:
- **Marginal cost**: what one more unit costs. Pricing and free-tier decisions depend on it, not on the average.
- **Shared cost**: a cluster, a NAT gateway, a logging platform serve many teams. Split them by a fair driver (CPU requested, bytes ingested, requests), and write the rule down. Showing teams their share is **showback**; billing it to their budget is **chargeback**.

### Amortised vs. cash view
An upfront 3-year commitment is one big payment. Cost reports usually offer an **amortised** view that spreads it across the months it covers. Use the amortised view for unit costs, or one month will look terrible and the next 35 suspiciously cheap.

**Drill:** add `scale_traffic(u, factor)` to `exercise/cost.py`. It returns a **new** dict where `requests_per_month` and `egress_gb_per_month` are multiplied by `factor` and everything else (instances, storage) is unchanged; don't mutate `u`. Then compute the baseline at +40% traffic: `python3 -c 'import sys,json; sys.path.insert(0,"exercise"); import cost as c; p=json.load(open("data/prices.json")); u=c.scale_traffic(json.load(open("data/usage.json")),1.4); t=c.compute_cost(u["instances"],0,p)+c.storage_cost(u,p,False)+c.egress_cost(u,p,False); print(round(t,2), round(t/(u["requests_per_month"]/1e6),2))'` should print `7650.96 45.54`. The bill grew about 31%, but cost per 1M requests fell from 48.76: that's the answer to Check yourself question 3.

---

## 2. Right-sizing compute

### The method
1. Collect at least a couple of weeks of utilisation, so weekly peaks are in the data.
2. Use a high percentile (p95 or p99), not the average. The average hides the peak you need to survive.
3. Look at **every** resource: CPU, memory, network, disk IOPS. The one closest to its limit decides the size.
4. Pick a target that leaves headroom for the time it takes to add capacity (lesson 010, section 3).
5. Change in steps, watch latency and errors, and keep the rollback easy.

### Two ways to right-size
- **Fewer instances** (the lesson's `rightsize`): same instance type, smaller count.
- **Smaller or different instances**: same count, cheaper shape. If memory is the bottleneck and CPU is idle, a memory-optimised family gives more GB per dollar; the reverse for compute-optimised. ARM instances (AWS Graviton, for example) are often cheaper per vCPU-hour, if your images are built for `arm64`.

In Kubernetes, right-sizing means **requests**, not nodes. Nodes are packed by requests, so inflated requests waste nodes even when real usage is low. The Vertical Pod Autoscaler in recommendation mode, or `kubectl top` over time, gives realistic numbers.

### Gotchas
- **Burstable instances** (AWS `t` family and similar) look cheap but run on CPU credits. A service that is busy all day exhausts them and gets throttled, or pays for extra credits in "unlimited" mode.
- **Averages across a fleet hide hot spots.** One shard or one zone at 90% while the rest idle means the problem is balancing, not size.
- **Memory doesn't shrink.** Many runtimes keep the heap they grew to, so p95 memory reflects the past peak. That's still the safe number to size on.
- **Float arithmetic in `ceil`.** Multiply before you divide (`ceil(12 * 22 / 60)`, as the lesson does). Dividing first can leave a value like `5.000000000000001` that `ceil` rounds up to 6.

**Drill:** add `rightsize_multi(instances, cpu_pct, mem_pct, target_cpu, target_mem, min_instances)` that sizes on CPU and memory separately (reuse your `rightsize`) and returns the larger count. Check: `python3 -c 'import sys; sys.path.insert(0,"exercise"); import cost as c; print(c.rightsize_multi(12, 22, 70, 60, 80, 3), c.rightsize_multi(12, 22, 30, 60, 80, 3))'` should print `11 5`. With 70% p95 memory, CPU-only right-sizing to 5 instances would run out of memory. What instance family would you move to instead?

---

## 3. Spot and preemptible capacity

### What you're buying
Spot (AWS, Azure) and Spot/preemptible VMs (Google Cloud) are spare capacity sold at a deep discount that the provider can take back:

| Provider | Name | Notice before reclaim |
|---|---|---|
| AWS | Spot Instances | 2 minutes (plus an earlier, best-effort "rebalance recommendation") |
| Google Cloud | Spot VMs (preemptible VMs are the older variant, capped at 24 h) | 30 seconds |
| Azure | Spot Virtual Machines | 30 seconds, via Scheduled Events |

The discount varies by instance type, zone and time. The lesson's 65% is a typical figure, not a promise.

### What runs well on spot
- Stateless web and API replicas behind a load balancer, **with** an on-demand baseline.
- Batch jobs, CI runners, rendering, ML training that checkpoints.
- Not: single-replica databases, anything holding state only in memory, long jobs that can't resume.

### Making it survivable
- **Diversify.** Ask for several instance types and several zones. Reclaims hit one capacity pool (type plus zone) at a time, so ten pools rarely vanish together. On AWS the `price-capacity-optimized` allocation strategy picks pools that are less likely to be reclaimed.
- **Drain on notice.** In Kubernetes, a node termination handler (or Karpenter's interruption handling) cordons and drains the node, so pods get `SIGTERM` and their grace period. Keep `terminationGracePeriodSeconds` under the notice time.
- **Use PodDisruptionBudgets and topology spread**, so replicas don't all land on spot nodes in one zone.
- **Size the baseline for the worst case.** If all spot nodes go at once, the on-demand part must carry the load until replacements arrive, maybe at high utilisation, but up.

**Drill:** add `util_after_spot_loss(instances, util_pct, on_demand)`: the utilisation the remaining on-demand instances would run at if every spot instance vanished, given today's `instances` at `util_pct`. Then compare cost and risk for 0, 2 and 4 spot out of 5: `python3 -c 'import sys,json; sys.path.insert(0,"exercise"); import cost as c; p=json.load(open("data/prices.json")); print([round(c.compute_cost(5-s, s, p), 2) for s in (0, 2, 4)], c.util_after_spot_loss(12, 22, 3), c.util_after_spot_loss(12, 22, 1))'` should print `[350.4, 259.3, 168.19] 88.0 264.0`. Three on-demand instances survive at 88% (hot, but up); one would need 264%, which means an outage. That's why `spot_fraction` is 0.5 and not 0.8.

---

## 4. Commitments: savings plans and reservations

### The deal
You promise to pay for a level of usage for 1 or 3 years, whether you use it or not, and get a lower rate in return. Longer terms and paying more upfront give bigger discounts.

| Provider | Products |
|---|---|
| AWS | Savings Plans (Compute: any instance family, region, plus Fargate and Lambda; EC2 Instance: one family in one region, deeper discount) and Reserved Instances (Standard or Convertible) |
| Google Cloud | Committed use discounts (resource-based or spend-based), plus automatic sustained use discounts on some machine types |
| Azure | Reservations and the Azure savings plan for compute |

AWS Savings Plans commit to a **dollar amount per hour** of usage, not to a number of instances. The lesson's "instances" are a simplification.

### Break-even maths
A commitment with discount `d` costs `(1 − d)` of on-demand for every hour. On-demand costs the full price only for hours you use. So the commitment pays off when the committed capacity is busy more than `1 − d` of the time:

```
break-even utilisation = 1 − d        e.g. d = 40%  ->  used more than 60% of hours
```

### Commit to the floor, not the average
- Commit only to the **steady baseline**: the usage you'd have at 3 a.m. on a quiet Sunday, after right-sizing.
- Right-size and move to spot **first**, then commit. Committing first locks in the waste.
- Prefer flexible products (Compute Savings Plans, Convertible RIs, spend-based CUDs) when you expect to change instance families or regions.
- Commitments don't stack with spot: spot is already discounted, so only the on-demand part benefits.
- Track **utilisation** (how much of the commitment you used) and **coverage** (how much of eligible usage it covered) monthly. Both are standard reports in the cost tools.

**Drill:** add `committed_compute_cost(committed, on_demand, spot, p, discount)`: `committed` instances are paid at `(1 − discount)` of the on-demand rate all month whether used or not, on-demand instances beyond `committed` pay full price, and spot instances pay the spot price (reuse `compute_cost`). Check with the right-sized fleet (3 on-demand, 2 spot) and a 40% discount: `python3 -c 'import sys,json; sys.path.insert(0,"exercise"); import cost as c; p=json.load(open("data/prices.json")); print([round(c.committed_compute_cost(k, 3, 2, p, 0.4), 2) for k in (0, 3, 5)])'` should print `[259.3, 175.2, 259.3]`. Committing to the 3-instance floor saves about a third; committing to all 5 wastes the whole saving, because two committed "slots" sit idle while spot does that work.

---

## 5. Storage tiering and lifecycle rules

### Storage classes (AWS S3 as the example)

| Class | Minimum storage duration | Retrieval |
|---|---|---|
| S3 Standard | none | instant, no retrieval fee |
| S3 Intelligent-Tiering | none | instant for its default tiers; small per-object monitoring fee |
| S3 Standard-IA / One Zone-IA | 30 days | instant, per-GB retrieval fee |
| S3 Glacier Instant Retrieval | 90 days | instant, higher per-GB fee |
| S3 Glacier Flexible Retrieval | 90 days | minutes to hours |
| S3 Glacier Deep Archive | 180 days | within 12 hours (standard) |

Other providers have the same shape (Google Cloud Standard / Nearline / Coldline / Archive, Azure Hot / Cool / Cold / Archive), with their own minimums and fees.

### The hidden charges
- **Retrieval per GB**: the lesson's `object_infrequent_retrieval_per_gb`. Frequent reads turn a saving into a loss.
- **Minimum duration**: delete or move an object early and you're billed for the rest of the minimum anyway.
- **Minimum object size**: IA classes bill small objects as if they were 128 KB. Millions of tiny files can cost more in IA than in Standard.
- **Per-request fees**: lifecycle transitions are billed per object. Moving 100 million small objects costs real money once.

### Lifecycle rules
Express tiering as configuration, not as a cron job someone forgets. An S3 lifecycle configuration (JSON, as used by `aws s3api put-bucket-lifecycle-configuration`):

```json
{
  "Rules": [
    {
      "ID": "orders-exports",
      "Filter": { "Prefix": "exports/" },
      "Status": "Enabled",
      "Transitions": [
        { "Days": 30, "StorageClass": "STANDARD_IA" },
        { "Days": 180, "StorageClass": "GLACIER" }
      ],
      "Expiration": { "Days": 730 },
      "NoncurrentVersionExpiration": { "NoncurrentDays": 30 },
      "AbortIncompleteMultipartUpload": { "DaysAfterInitiation": 7 }
    }
  ]
}
```

The last two lines catch two classic leaks: old versions piling up in a versioned bucket, and parts of failed multipart uploads that are billed but invisible in a normal listing.

If you can't predict access patterns, Intelligent-Tiering moves objects between tiers based on actual access, for a small monitoring fee per object.

**Drill:** add `tiering_breakeven_reads_gb(gb_moved, p)`: how many GB per month you can read from infrequent access before tiering costs more than leaving the data in standard. (Saving per month is `gb_moved × (standard − infrequent)`; each GB read costs the retrieval fee.) Check, then try the README's "10 TB of reads" question and a 20 TB one: `python3 -c 'import sys,json; sys.path.insert(0,"exercise"); import cost as c; p=json.load(open("data/prices.json")); u=json.load(open("data/usage.json")); print(round(c.tiering_breakeven_reads_gb(16000, p)), round(c.storage_cost(dict(u, object_cold_reads_gb_per_month=10000), p, True), 2), round(c.storage_cost(dict(u, object_cold_reads_gb_per_month=20000), p, True), 2))'` should print `16800 442.0 542.0`. At 20 TB/month the tiered bill (542) is higher than the untiered baseline (510): tiering now loses money.

---

## 6. Network: egress, CDN and cross-zone traffic

### Where data transfer is billed
| Path | Typical billing |
|---|---|
| Internet → cloud (ingress) | usually free |
| Cloud → internet (egress) | per GB, tiered; often the biggest surprise |
| Between zones in one region | billed per GB on major clouds (on AWS, in each direction) |
| Between regions | billed per GB, more than cross-zone |
| Through a managed NAT gateway | hourly charge **plus** a per-GB processing charge |
| Same zone, private IPs | usually free |

### CDN maths
With a CDN, every byte pays the CDN rate, and cache misses also pay to fetch from the origin. A CDN only saves money when:

```
cdn_price < hit_ratio × internet_price      ->     hit_ratio > cdn_price / internet_price
```

With the lesson's prices that's about 39%. In real life, origin-to-CDN pricing is often better than the lesson's model: AWS doesn't charge for data transfer from AWS origins to CloudFront, for example. Check your provider's terms.

Raise the hit ratio before buying anything:
- Send `Cache-Control` headers (`public, max-age=…`, `s-maxage` for shared caches only). Content-hash file names (`app.3f9c2e.js`) let you cache for a year safely.
- Keep the **cache key** small: ignore query parameters, cookies and headers that don't change the response. One tracking parameter in the key can split every object into thousands of variants.
- Compress (`gzip`, `br`) and serve modern image formats. Fewer bytes is the cheapest egress.

### Internal traffic
- Chatty services spread across zones pay for every cross-zone call. Kubernetes can prefer same-zone endpoints: the `service.kubernetes.io/topology-mode: Auto` annotation (topology-aware routing), or `spec.trafficDistribution: PreferClose` on a Service (on by default since Kubernetes 1.31). Both trade some load balance for locality.
- Traffic from private subnets to object storage through a NAT gateway pays the NAT processing charge. On AWS, a **gateway VPC endpoint** for S3 or DynamoDB avoids it and has no extra charge.
- Replicated databases and multi-AZ setups pay cross-zone traffic for replication. That's usually the right trade for reliability, but put it in the estimate.

**Drill:** add `cdn_breakeven_hit_ratio(p)` (the ratio below which the CDN costs more than plain egress). Then answer the README's "hit ratio drops to 0.5" question: `python3 -c 'import sys,json; sys.path.insert(0,"exercise"); import cost as c; p=json.load(open("data/prices.json")); u=json.load(open("data/usage.json")); print(round(c.cdn_breakeven_hit_ratio(p), 3), [round(c.egress_cost(dict(u, cdn_cache_hit_ratio=h), p, True), 2) for h in (0.85, 0.5, 0.3)])'` should print `0.389 [2425.0, 4000.0, 4900.0]`. At 0.3 the CDN costs more than the 4,500 baseline: a cache-key bug can turn your biggest saving into a loss.

---

## 7. Deleting idle resources

### The usual suspects
| Resource | Why it's forgotten |
|---|---|
| Unattached block volumes | instance deleted, volume set not to delete on termination |
| Old snapshots and images | created by backup jobs with no retention rule |
| Idle load balancers, static IPs | the service moved; some providers charge for unused public IPs |
| Dev and test clusters, preview environments | nobody owns turning them off |
| Oversized log retention, debug-level logs | turned on during an incident, never turned off |
| Abandoned object storage | old exports, failed multipart uploads (section 5) |

### Safe deletion is a process
1. **Find** candidates: cost tools list idle and unattached resources; tags (section 8) tell you who owns them.
2. **Notify** the owner, or the team in the tag. No owner after a deadline means it's a candidate.
3. **Stop or snapshot first** where possible (stop the instance, scale to zero, take a final cheap snapshot).
4. **Delete** after a grace period. Keep the snapshot for a limited time, with its own expiry.

### Stop idling by design
- **TTLs on temporary things**: preview environments that delete themselves when the PR closes, dev clusters with a "delete after" tag that a scheduled job enforces.
- **Schedules**: dev and staging that run only in working hours run roughly a third of the week's hours (for example 12 h × 5 days = 60 of 168).
- **Infrastructure as code**: if every resource comes from Terraform (lesson 007), anything not in the code is suspicious, and `terraform destroy` really removes the whole environment.
- **Log levels and retention as config**: set retention on every log group and bucket when you create it.

**Drill:** add `idle_cost(volume_gbs, idle_instances, p)`: monthly cost of a list of unattached block volume sizes plus `idle_instances` on-demand instances left running (reuse `compute_cost`). Check a realistic leftover, three 200 GB volumes and a forgotten 3-node dev cluster: `python3 -c 'import sys,json; sys.path.insert(0,"exercise"); import cost as c; p=json.load(open("data/prices.json")); print(round(c.idle_cost([200, 200, 200], 3, p), 2))'` should print `270.24`. That's more than the whole optimised compute line (259.30) of a production API.

---

## 8. Process: tags, budgets and cost in design docs

### Tagging that works
- Agree on a small required set, for example `team`, `service`, `env`, and maybe `cost-center`. Fewer tags that are always present beat many that are sometimes present.
- **Enforce at creation**: Terraform `default_tags` on the AWS provider, a policy check in CI, or organisation policies (AWS tag policies, Azure Policy, Google Cloud organisation policies) that deny untagged resources.
- **Activate tags for billing**. On AWS, a tag shows up in cost reports only after you activate it as a cost allocation tag; check how your provider treats history from before activation.
- In Kubernetes, the cloud bill sees nodes, not pods. Tools like OpenCost (a CNCF project) split node cost by namespace and label, so use consistent labels there too.

```hcl
provider "aws" {
  region = "eu-west-1"
  default_tags {
    tags = {
      team    = "core"
      service = "orders-api"
      env     = "prod"
    }
  }
}
```

Some things can't be tagged, or the tag doesn't reach the bill (some data transfer and shared services). Report "untagged" as its own line and drive it down; don't spread it silently.

### Budgets and anomaly alerts
- Set **budgets** per account or per team, with alerts on **forecasted** spend, not only actual: you want to know on day 5 that the month will be 40% over, not on day 30.
- Turn on **anomaly detection** (AWS Cost Anomaly Detection and the equivalents on other clouds) for sudden spikes: a runaway job, a leaked key mining crypto, a retry storm.
- Route alerts to the owning team, like any other alert (lesson 009).

### Cost in the design process
- Every design doc gets a cost line: "adds ~$X/month at current traffic, ~$Y at 10x". The lesson's `cost.py` is that estimate in miniature.
- Show the cost diff in pull requests that change infrastructure. Infracost does this for Terraform.
- A monthly review of cost per unit, top movers by tag, commitment coverage and the idle list. Thirty minutes a month beats a yearly emergency.

**Drill:** add `missing_tags(resources, required=("team", "service", "env"))`, where each resource is a dict with a `name` and an optional `tags` dict. Return a list of `(name, sorted_missing_keys)` for resources missing any required tag; an empty value counts as missing. Check: `python3 -c 'import sys; sys.path.insert(0,"exercise"); import cost as c; print(c.missing_tags([{"name": "orders-api", "tags": {"team": "core", "service": "orders", "env": "prod"}}, {"name": "tmp-db", "tags": {"team": "core", "env": ""}}, {"name": "old-vol"}]))'` should print `[('tmp-db', ['env', 'service']), ('old-vol', ['env', 'service', 'team'])]`. In a real setup this check would run in CI against `terraform show -json` output.

---

## Further reading
- [AWS Well-Architected: Cost Optimization pillar](https://docs.aws.amazon.com/wellarchitected/latest/cost-optimization-pillar/welcome.html)
- [FinOps Foundation: FinOps framework](https://www.finops.org/framework/)
- [Amazon EC2: Spot Instance interruptions](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/spot-interruptions.html) and [Google Cloud: Spot VMs](https://cloud.google.com/compute/docs/instances/spot)
- [AWS Savings Plans user guide](https://docs.aws.amazon.com/savingsplans/latest/userguide/what-is-savings-plans.html)
- [Amazon S3: Managing the lifecycle of objects](https://docs.aws.amazon.com/AmazonS3/latest/userguide/object-lifecycle-mgmt.html) and [S3 storage classes](https://aws.amazon.com/s3/storage-classes/)
- [Kubernetes: Topology Aware Routing](https://kubernetes.io/docs/concepts/services-networking/topology-aware-routing/)
- [OpenCost documentation](https://www.opencost.io/docs/)
- [Infracost documentation](https://www.infracost.io/docs/)

Back to [the lesson](README.md).
