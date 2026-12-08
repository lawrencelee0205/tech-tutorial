# 001 · Cloud fundamentals: regions, zones and accounts

> Track: `cloud` · Level: beginner · Time: ~25 min

## Why it matters (2 min)
The first cloud decisions are the hardest to undo: which regions your data lives in, and how you split accounts or projects. Get the region wrong and you may break a data-residency promise to customers. Put dev and prod in one account and a test script can delete production, and nobody can tell from the bill which team spent what. These are legal, organisational and risk decisions. A tool can generate the config, but only someone who knows the business can say whether "eu-west-2" is acceptable (it's London, and the UK is not in the EU).

## Core concepts (8–10 min)

**Physical layout** (the same idea on every cloud):

```
 Region  eu-central-1 / europe-west3  (a metro area; you pick it, data stays there)
 ├── Zone  eu-central-1a / europe-west3-a   one or more data centres, own power/cooling/network
 ├── Zone  eu-central-1b / europe-west3-b   a few ms apart, connected by fast private fibre
 └── Zone  eu-central-1c / europe-west3-c
```

| Failure you want to survive | Spread across | Cost of doing so |
|---|---|---|
| A server or rack dies | several instances | small |
| A **zone** goes down (power, network, fire) | **2–3 zones in one region** | small: the default for prod |
| A whole **region** goes down or is cut off | **2 regions** | large: data replication, DR runbooks (lesson 010) |

Picking a region: **(1) where the data may legally live**, (2) latency to users, (3) which services exist there, (4) price (it varies by region by 10–30%).

**Logical layout: the account/project is your blast-radius, billing and permission boundary.**

| | AWS | GCP |
|---|---|---|
| Top | Organization (management account) | Organization (tied to a domain) |
| Grouping | Organizational Units (OUs) | Folders |
| Where resources live | **Account** (12-digit ID) | **Project** (globally unique ID) |
| Region scope | most resources are regional; IAM is global | many resources regional; VPCs are **global**; IAM is per resource |
| Guardrails from above | Service Control Policies (on OUs) | Organization Policies (on folders) |

The usual starting **landing zone**:
- **one account/project per environment** (prod, staging, dev), so dev can't touch prod and each has its own bill and budget;
- a **log-archive** account/project that collects audit logs, which prod admins can read but not delete;
- a **security** account/project for security tooling;
- **required tags/labels** (`team`, `service`, `env`, `cost-center`) so every dollar has an owner.

**Shared responsibility.** The provider secures the data centres, hardware and the managed service itself. You secure everything you configure: who has access, what's public, what's encrypted, which ports are open. Nearly every cloud breach in the news is on the customer side of that line.

## Hands-on (10–15 min)
You're setting up AWS and GCP for **Orderly**, an EU SaaS. Fix and complete `exercise/landing-zone.yaml` so it meets these requirements:

1. Customer data stays in the **EU** (jurisdiction, not region name; look in `data/regions.json`).
2. Each cloud has a **primary** and a different **DR** region, both in the EU.
3. **prod, staging and dev** each get their own AWS account and GCP project, a monthly budget, and zones in the primary region. **Prod spans at least 2 zones.**
4. A **log-archive** account/project, separate from all application environments.
5. Required tags: `team`, `service`, `env`, `cost-center`.

```bash
cd tracks/cloud
./1-beginner/001-cloud-fundamentals-regions-and-accounts/check.sh
```

Done = `PASS`. The checker uses real zone names, so watch out: GCP's `europe-west1` has no zone `-a`.

**Try it for real (free, nothing billable):** after the safety steps in the [track README](../../README.md#before-you-touch-a-real-account-do-this-once-15-min), list what your account can see:

```bash
aws ec2 describe-regions --query 'Regions[].RegionName' --output text
aws ec2 describe-availability-zones --region eu-central-1 --query 'AvailabilityZones[].[ZoneName,ZoneId]' --output table
gcloud compute regions list --format='value(name)'
gcloud compute zones list --filter='region:europe-west3' --format='value(name)'
```

Notice AWS's `ZoneId` (`euc1-az1`): zone *names* like `eu-central-1a` are shuffled per account, IDs are not. That matters when two accounts must line up on the same physical zone.

## Check yourself
1. Your app runs in 3 zones of one region. Which failure does that protect against, and which does it not?
2. Why put dev and prod in separate accounts/projects instead of one account with good naming and IAM?
3. A teammate proposes `eu-west-2` (AWS) for an "EU-only" customer. What do you check, and what do you tell them?

<details>
<summary>Answers</summary>

1. It survives a single zone failure (power, network, a data centre outage) and individual machine failures. It does not survive a regional outage or a region-wide control-plane problem; for that you need a second region and a DR plan (lesson 010).
2. The account/project is the hard boundary: permissions, quotas, network, and the bill are all scoped to it. With one account, a mistaken `terraform destroy`, an over-broad IAM policy or a leaked dev key can reach prod, you hit shared quotas, and costs are hard to attribute. Separate accounts make the safe thing the default instead of relying on every policy being right.
3. Check the region's location, not its name: eu-west-2 is London, which is in the UK and outside the EU since Brexit. Check the actual contract wording ("EU" vs "EEA" vs "Europe"), then propose an EU region (eu-central-1 Frankfurt, eu-west-1 Ireland, eu-west-3 Paris, …). Also check where backups, logs and DR copies go; they must respect the same rule.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): zones and zone IDs, global vs regional services, the resource hierarchy, quotas, and choosing a region, each with a drill
- [AWS: Regions and Availability Zones](https://docs.aws.amazon.com/global-infrastructure/latest/regions/aws-regions-availability-zones.html)
- [GCP: Geography and regions](https://cloud.google.com/docs/geography-and-regions)
- [AWS: Organizing your environment using multiple accounts](https://docs.aws.amazon.com/whitepapers/latest/organizing-your-aws-environment/organizing-your-aws-environment.html)
- [GCP: Resource hierarchy](https://cloud.google.com/resource-manager/docs/cloud-platform-resource-hierarchy)

## Next
→ [002 · Identity and access (IAM)](../002-identity-and-access-iam/)
