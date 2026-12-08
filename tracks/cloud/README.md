# Cloud track (AWS and GCP, provider-neutral)

**Goal:** understand what the big clouds actually sell (identity, storage, compute, networking, managed data, messaging) well enough to design, secure and pay for a real system on either AWS or GCP.

Each lesson teaches the **concept first**, then shows it on **AWS and GCP side by side**. The names differ (IAM role vs service account, VPC vs VPC, S3 vs GCS), the ideas mostly don't, and the places where they really differ are worth knowing. Azure names are in [the cheat sheet](#aws--gcp--azure-cheat-sheet) for reference.

Clouds will happily let an AI generate a working config that is public, over-privileged or ten times too expensive. Knowing what "safe and sensible" looks like is the human part of the job.

Builds on: [infra 004 networking](../infra/1-beginner/004-networking-dns-and-tls/), [infra 007 Terraform](../infra/2-intermediate/007-terraform-basics/) and [infra 011 security](../infra/3-advanced/011-security-and-secrets/). Do those first if Terraform is new to you.

## Setup

Three levels; you only need the first to pass a lesson.

| Level | Needs | What you get |
|---|---|---|
| **1. Check** | bash + `python3` (stdlib) | `check.sh` runs offline: validates your Terraform, policies, YAML and Python against the lesson's rules. If `terraform` is installed it also runs `terraform validate`. |
| **2. Run it locally** | Docker, `pip install -r requirements.txt`, optionally [Terraform](https://developer.hashicorp.com/terraform/install) / [OpenTofu](https://opentofu.org/docs/intro/install/) and the [AWS CLI](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html) | Emulators for S3, SQS, SNS, DynamoDB, IAM, KMS, Secrets Manager (via [moto](https://docs.getmoto.org/)), Cloud Storage ([fake-gcs-server](https://github.com/fsouza/fake-gcs-server)), Pub/Sub and Firestore ([Google's emulators](https://cloud.google.com/pubsub/docs/emulator)). Free, offline, nothing to clean up. |
| **3. Try it for real** | An [AWS Free Tier](https://aws.amazon.com/free/) and/or [GCP Free Tier](https://cloud.google.com/free) account | The real thing, including the bits emulators fake (IAM enforcement, networking, load balancers). Optional, and only after the safety steps below. |

```bash
cd tracks/cloud
python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt   # level 2
docker compose -f emulators/compose.yaml up -d
source emulators/env.sh
```

Emulators are not the cloud: they mostly **don't enforce IAM**, don't do real networking, and cover only part of each API. Use them to learn the API shape and your code paths; use a real account to learn the permissions and the bill.

### Before you touch a real account (do this once, ~15 min)

1. **Never use the root / owner login day to day.** AWS: enable MFA on root, create an IAM Identity Center user. GCP: enable 2-step verification on your Google account.
2. **Set a budget alert at a small amount** (for example $5): [AWS Budgets](https://docs.aws.amazon.com/cost-management/latest/userguide/budgets-create.html), [GCP budgets](https://cloud.google.com/billing/docs/how-to/budgets). An alert is a notification, **not** a cap: it does not stop spending.
3. **Use one dedicated sandbox**: a separate AWS account or a GCP project called something like `tutorial-sandbox`, so you can delete everything at once. In GCP, deleting the project is the cleanup.
4. **Use short-lived credentials**: `aws sso login` / `gcloud auth login`. Don't create long-lived access keys, and never paste keys into `.env`, chat or an AI tool.
5. **Clean up the same day.** Each lesson's "Try it for real" ends with a cleanup step. `terraform destroy` is your friend; in GCP, `gcloud projects delete` is the big hammer.

Free tiers change. Check the current limits on the provider's page before you create anything that runs by the hour (NAT gateways, load balancers, managed databases are the usual surprises).

## Running a lesson

```bash
cd tracks/cloud
./1-beginner/001-cloud-fundamentals-regions-and-accounts/check.sh              # your exercise
./1-beginner/001-cloud-fundamentals-regions-and-accounts/check.sh --solution   # the reference solution
```

## Lessons

| # | Lesson | You build |
|---|---|---|
| 001 | [Cloud fundamentals: regions, zones and accounts](1-beginner/001-cloud-fundamentals-regions-and-accounts/) | a landing-zone plan for AWS and GCP |
| 002 | [Identity and access (IAM)](1-beginner/002-identity-and-access-iam/) | least-privilege policies, tested by a mini policy evaluator |
| 003 | [Object storage: S3 and Cloud Storage](1-beginner/003-object-storage-s3-and-gcs/) | private, versioned, lifecycle-managed buckets in Terraform |
| 004 | [Compute: VMs, containers and serverless](1-beginner/004-compute-vms-containers-and-serverless/) | compute choices for five workloads, plus a container service spec |
| 005 | [VPC networking](2-intermediate/005-vpc-networking/) | a two-zone VPC with public/private subnets and tight firewall rules |
| 006 | [Managed databases](2-intermediate/006-managed-databases/) | an HA, encrypted, backed-up Postgres on RDS and Cloud SQL |
| 007 | [Serverless and messaging](2-intermediate/007-serverless-and-messaging/) | an idempotent queue consumer with partial-batch failure and a DLQ |
| 008 | [Terraform on AWS and GCP](2-intermediate/008-terraform-on-aws-and-gcp/) | remote state, a reusable module, per-environment config |
| 009 | [Load balancers, DNS and CDN](3-advanced/009-load-balancers-dns-and-cdn/) | an HTTPS load balancer with health checks and a CDN in front |
| 010 | [High availability and disaster recovery](3-advanced/010-high-availability-and-disaster-recovery/) | availability maths and a DR plan with RPO/RTO per tier |
| 011 | [Cloud security: KMS, secrets and audit](3-advanced/011-cloud-security-kms-secrets-and-audit/) | encryption keys, secrets, audit trails and org guardrails |
| 012 | [FinOps: cloud cost governance](3-advanced/012-finops-cloud-cost-governance/) | tag policy, budgets as code and a commitment-coverage calculator |

## AWS ↔ GCP ↔ Azure cheat sheet

| Concept | AWS | GCP | Azure |
|---|---|---|---|
| Top-level container / billing boundary | Account (in an Organization) | Project (in an Organization / Folder) | Subscription (in a Management Group) |
| Human identity | IAM Identity Center user / IAM user | Google account / Cloud Identity user | Entra ID user |
| Workload identity | IAM role | Service account | Managed identity |
| Permissions | JSON policy attached to identity/resource | Role bindings on a resource (allow policy) | Role assignments (RBAC) |
| Org guardrails | Service Control Policies (SCPs) | Organization Policies | Azure Policy |
| Object storage | S3 | Cloud Storage (GCS) | Blob Storage |
| VMs | EC2 | Compute Engine | Virtual Machines |
| Serverless containers | ECS on Fargate, App Runner | Cloud Run | Container Apps |
| Functions | Lambda | Cloud Run functions | Functions |
| Managed Kubernetes | EKS | GKE | AKS |
| Private network | VPC (regional) | VPC (global, subnets regional) | Virtual Network |
| Firewall | Security groups + NACLs | VPC firewall rules / policies | Network security groups |
| Managed relational DB | RDS, Aurora | Cloud SQL, AlloyDB | Azure SQL, Database for PostgreSQL |
| Key-value / document DB | DynamoDB | Firestore, Bigtable | Cosmos DB |
| Queue | SQS | Pub/Sub (pull) / Cloud Tasks | Service Bus / Storage Queues |
| Pub/sub | SNS, EventBridge | Pub/Sub, Eventarc | Event Grid |
| Load balancer | ALB / NLB | Cloud Load Balancing | Application Gateway / Load Balancer |
| DNS | Route 53 | Cloud DNS | Azure DNS |
| CDN | CloudFront | Cloud CDN | Front Door |
| Keys | KMS | Cloud KMS | Key Vault |
| Secrets | Secrets Manager | Secret Manager | Key Vault |
| Audit log | CloudTrail | Cloud Audit Logs | Activity Log |
| Metrics / logs | CloudWatch | Cloud Monitoring / Logging | Azure Monitor |
| Budgets | AWS Budgets | Cloud Billing budgets | Cost Management budgets |

Also see the Cloud section of [ROADMAP.md](../../ROADMAP.md#cloud-aws-and-gcp).
