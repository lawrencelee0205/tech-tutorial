# 001 · Deep dive: Cloud fundamentals

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/landing-zone.yaml` (or a command to run) that you can verify with `./check.sh`.

Contents:
1. [Zones: names, IDs and what "independent" means](#1-zones-names-ids-and-what-independent-means)
2. [Global, regional and zonal services](#2-global-regional-and-zonal-services)
3. [The resource hierarchy and where policies attach](#3-the-resource-hierarchy-and-where-policies-attach)
4. [Quotas and limits](#4-quotas-and-limits)
5. [Choosing a region](#5-choosing-a-region)

---

## 1. Zones: names, IDs and what "independent" means

A zone is one or more data centres with independent power, cooling and networking, a few kilometres from the others in its region and connected by low-latency links (typically < 2 ms round trip). Providers design zones so a fire, flood or power fault takes out at most one.

**AWS shuffles zone names per account.** Your `eu-central-1a` may be my `eu-central-1b`. This spreads load (everyone picks "a" first). The stable identifier is the **zone ID** (`euc1-az1`). When two accounts must agree on the same physical zone (shared VPC subnets, a latency-sensitive peer), compare IDs. GCP zone names are the same for everyone.

**Zones are not all equal.** Newer instance types or GPUs may exist in only some zones; capacity for a given type can run out in one zone. Spreading across zones also helps you get capacity.

**Cross-zone traffic costs money** on both clouds (roughly $0.01/GB each way on AWS). A chatty service with its database in another zone pays for every byte. Zone-aware routing (lesson 009) is how big systems reduce that.

**Drill:** move prod's GCP zones to `europe-west1-a` and `europe-west1-b` (change the GCP primary to `europe-west1` too). Run the check, read the error, and fix it with zones that actually exist.

## 2. Global, regional and zonal services

| Scope | AWS examples | GCP examples | What fails with it |
|---|---|---|---|
| Global | IAM, Route 53, CloudFront, Organizations | IAM, Cloud DNS, global load balancer, **VPC networks** | rare, but large |
| Regional | S3 buckets, SQS, Lambda, DynamoDB, VPCs, RDS Multi-AZ | Cloud Storage regional buckets, Pub/Sub topics (regional endpoints), Cloud Run, subnets, regional Cloud SQL | one region |
| Zonal | EC2 instances, EBS volumes, subnets | Compute Engine VMs, persistent disks | one zone |

Consequences:
- An EBS volume / persistent disk can only attach to a VM in the **same zone**. Moving zones means a snapshot and restore.
- An AWS subnet lives in exactly one zone; a GCP subnet is regional and spans all zones. That's why an AWS VPC design lists "one subnet per zone per tier" and a GCP design doesn't (lesson 005).
- "Global" control planes (IAM, DNS) are the most reliable parts of the cloud, but when they fail everything fails. Some providers make the global control plane depend on one home region (AWS IAM writes go through us-east-1), so a regional outage can affect your ability to *change* IAM even if reads keep working.

**Drill:** for each item in your landing zone (accounts, regions, zones), write a one-line comment saying whether it's global, regional or zonal. Then answer: if `eu-central-1` is down for a day, what in your plan still works?

## 3. The resource hierarchy and where policies attach

```
AWS                                        GCP
Organization (management account)          Organization (example.com)
 └─ OU: Workloads                           └─ Folder: Workloads
     ├─ OU: Prod  ← SCP: deny non-EU regions    ├─ Folder: Prod  ← Org Policy: gcp.resourceLocations = in:eu-locations
     │   └─ Account: orderly-prod                │   └─ Project: orderly-prod
     └─ OU: NonProd                              └─ Folder: NonProd
         ├─ Account: orderly-staging                 ├─ Project: orderly-staging
         └─ Account: orderly-dev                     └─ Project: orderly-dev
 └─ OU: Security                            └─ Folder: Security
     ├─ Account: log-archive                    ├─ Project: log-archive
     └─ Account: security                       └─ Project: security
```

Policies attached higher up **inherit** downward. On AWS, SCPs only ever **restrict** what accounts can do (they never grant). GCP org policies constrain resource configuration (allowed locations, no public IPs, no service-account keys), and IAM allow bindings on a folder are inherited by every project in it, which is convenient and dangerous: an `Owner` on the Prod folder is owner of every prod project.

The management account (AWS) should run **nothing** but the organisation itself: SCPs do not apply to it.

**Drill:** add an `org_guardrails` list to your landing zone with two rules you'd enforce from the top (e.g. "deny regions outside EU", "deny disabling the audit trail"). The checker ignores it; the point is to say them in your own words. Lesson 011 implements them.

## 4. Quotas and limits

Every account/project starts with **quotas**: vCPUs per region, VPCs per region, IP addresses, API requests per second. New accounts often have low limits, and raising them takes a support request that can take hours to days.

- Check quotas **before** a launch or a load test, not during. AWS: Service Quotas console / `aws service-quotas list-service-quotas --service-code ec2`. GCP: `gcloud compute regions describe europe-west3` shows quota usage.
- Quotas are per account/project, which is one more reason to separate environments: a dev load test can't eat prod's vCPU quota.
- Some limits are hard (cannot be raised). Design around those, e.g. max object size, max Lambda duration (15 min), max Pub/Sub message size (10 MB).

**Drill:** add a `quotas_to_check` list to your prod environment with three quotas you'd verify before launch, and why each matters for Orderly.

## 5. Choosing a region

A decision table you can reuse:

| Criterion | Question | Hard or soft? |
|---|---|---|
| Jurisdiction | Where may the data legally be stored *and processed*? Backups and logs included? | hard |
| Services | Does the region have every service you need (a GPU type, a managed DB version)? | hard |
| Latency | Where are users? ~1 ms per 100 km of fibre each way, plus routing | soft |
| Price | Same instance can be 10–30% cheaper in another region | soft |
| Carbon | Providers publish per-region carbon data | soft |
| Pairing | Is there a second region in the same jurisdiction for DR? | depends on RTO |

A common mistake is choosing `us-east-1` by default because tutorials use it: it's one of the oldest, busiest AWS regions and has had some of the most visible outages. Choose deliberately.

**Drill:** suppose Orderly signs a Swiss bank that requires data in Switzerland. Which regions in `data/regions.json` qualify? Is there a second region in the same jurisdiction for DR on either cloud? What would you propose instead?
