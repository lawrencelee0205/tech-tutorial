# 012 · Cost-aware design

> Track: `infra` · Level: advanced · Time: ~30 min

## Why it matters (2 min)
The cloud bill is an architecture review that arrives every month. Engineers who can say "this feature costs $0.40 per thousand users, and here's how to halve it" get trusted with bigger decisions. Cost optimisation is always a trade-off against reliability, latency or team time: spot instances can vanish, cold storage is slow and charges per read, a smaller fleet has less headroom. Making that trade is a judgment call about your workload; no tool makes it for you.

## Core concepts (8–10 min)

**Unit economics first.** Total spend going up is fine if traffic grew faster. Track **cost per unit of value**: per 1M requests, per active user, per order. That's the number to put on a dashboard and watch for regressions.

**Where the money usually goes, and the levers:**

| Line item | Lever | Trade-off to judge |
|---|---|---|
| Compute | **right-size** from p95 usage, not guesses | less headroom: pair it with autoscaling (lesson 010) |
| Compute | **spot / preemptible** (−60–90%) | can be reclaimed with ~2 min notice: stateless, multi-AZ, keep an on-demand baseline |
| Compute | **commitments** (savings plans, reserved, −30–60%) | pay for 1–3 years regardless; commit only to the steady baseline |
| Storage | **tiering** / lifecycle rules (standard → infrequent → archive) | retrieval fees and minimum storage durations; archive reads take hours |
| Network | **CDN** for public content, keep traffic inside one AZ/region | egress is often the surprise #1 line item; cross-AZ traffic is billed too |
| Everything | **delete** idle stuff: unattached volumes, old snapshots, forgotten dev clusters, debug-level logs | needs tagging/ownership to know what's safe to delete |

**Right-sizing maths** (same shape as the HPA formula):

```
needed = max(min_instances, ceil(instances × p95_util / target_util))
         ceil(12 × 22% / 60%) = ceil(4.4) = 5
```

**Spot maths:** spot price = on-demand × (1 − discount). Run a stable on-demand baseline plus a spot share, and make sure losing every spot node at once is survivable.

**Tiering maths:** cheaper per GB-month, but you pay per GB read. Moving data that is read often makes things *more* expensive. Check access patterns first (e.g. S3 Storage Lens / access logs).

**Process beats one-off heroics:** tag every resource with `team`/`service`/`env`, set budget alerts, review cost per unit monthly, and make cost visible in design docs ("this adds ~$X/month at current traffic").

## Hands-on (10–15 min)
`data/usage.json` describes one month of the orders API; `data/prices.json` is an illustrative price sheet. Complete `exercise/cost.py` (`compute_cost`, `rightsize`, `storage_cost`, `egress_cost`) so the output matches `expected.txt`.

Before you code, **guess** which baseline line item is biggest and what % you'll save. Then check yourself.

```bash
cd tracks/infra/3-advanced/012-cost-aware-design
python3 exercise/cost.py data/prices.json data/usage.json
./check.sh
```

Then play: what happens to `per_1M_requests` if the CDN hit ratio drops to 0.5? If the cold data is actually read 10 TB/month?

Done = `PASS`. Real-world tools: [Infracost](https://www.infracost.io/docs/) shows the cost diff of a Terraform PR, and every cloud has a pricing calculator and a cost explorer with tag-based breakdowns.

## Check yourself
1. Compute is the line everyone optimises first. In this model, which change saved the most dollars, and what does that teach you?
2. Why keep 3 on-demand instances instead of running all 5 on spot for even bigger savings?
3. Finance asks why the bill grew 30% this quarter. What's the first number you look at?

<details>
<summary>Answers</summary>

1. The CDN: egress went from $4,500 to $2,425, about $2,075 saved, more than all the compute changes combined (~$580). Measure before optimising; the biggest line item is often not the one engineers think about.
2. Spot capacity can be reclaimed all at once, especially for one instance type in one zone. An on-demand baseline keeps the service up while spot nodes are replaced. Diversify instance types and zones for the spot share, and make sure the app drains gracefully on the 2-minute notice.
3. Cost per unit (per 1M requests / per active user). If traffic grew 40%, a 30% bigger bill is efficiency *improving*. If unit cost rose, break it down by tag (service/team) and by line item to find what changed.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (unit economics, right-sizing, spot capacity, commitments, storage tiering, network and CDN, deleting idle resources, tags and budgets), each with a drill
- [AWS Well-Architected: Cost Optimization pillar](https://docs.aws.amazon.com/wellarchitected/latest/cost-optimization-pillar/welcome.html)
- [FinOps Foundation: FinOps principles](https://www.finops.org/framework/principles/)
- [The Frugal Architect](https://thefrugalarchitect.com/)

## Next
You've finished the infra track: from a shell pipeline to a secured, observable, autoscaled and costed service. Go back to [ROADMAP.md](../../../../ROADMAP.md) and pick the next track.
