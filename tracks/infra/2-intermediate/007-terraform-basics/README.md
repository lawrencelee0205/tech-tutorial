# 007 · Terraform basics

> Track: `infra` · Level: intermediate · Time: ~30 min

## Why it matters (2 min)
Clicking resources together in a cloud console doesn't scale and can't be reviewed. Terraform turns infrastructure into code: you write the desired state, `plan` shows the diff, `apply` makes it real. The judgment lives in reading the plan. "1 to destroy" on a database is a very different change from "1 to add", and only someone who knows the system can tell whether that destroy is intended. This lesson uses local-only providers, so no cloud account and no bill.

## Core concepts (8–10 min)

```
 *.tf (desired)  ──►  terraform plan  ──►  diff vs state  ──►  terraform apply  ──►  real world
                                               ▲                                        │
                                       terraform.tfstate  ◄────────── records IDs ──────┘
```

| Concept | Example | Notes |
|---|---|---|
| Provider | `hashicorp/random`, `hashicorp/aws` | plugin that talks to an API; **pin versions** |
| Resource | `resource "random_pet" "service" { ... }` | something Terraform creates and owns |
| Variable | `variable "environment" { type = string }` | inputs; set with `-var`, `*.tfvars` or `TF_VAR_x` |
| Validation | `validation { condition = contains([...], var.x) }` | fail at plan time, not at 2 a.m. |
| Output | `output "service_name" { value = ... }` | values for humans or other tooling |
| Reference | `random_pet.service.id` | creates an implicit dependency (ordering) |
| State | `terraform.tfstate` | Terraform's memory of what it created |

**State is the dangerous part.**
- It maps your code to real resource IDs. Lose it, and Terraform tries to create everything again (or can't manage what already exists).
- It contains **secrets in plain text**: `random_password.db.result` sits there unencrypted. `sensitive = true` only hides values from CLI output.
- Teams keep state in a **remote backend** (S3 + locking, GCS, Terraform Cloud), encrypted, with access control, and **never commit it to git** (this repo's `.gitignore` excludes `*.tfstate*`).

**Read every plan.** Symbols: `+` create, `~` update in place, `-/+` **replace** (destroy then create, i.e. data loss for a database), `-` destroy. Some attribute changes force replacement; the plan says `# forces replacement`.

**Workflow:**

```bash
terraform init                           # download providers (writes .terraform/ and the lock file)
terraform fmt && terraform validate      # style + static checks
terraform plan -var-file=dev.tfvars      # preview the diff
terraform apply -var-file=dev.tfvars     # do it (asks for confirmation)
terraform output / terraform output -raw db_password
terraform state list                     # what Terraform thinks it manages
terraform destroy -var-file=dev.tfvars
```

Commit `.terraform.lock.hcl`: it pins exact provider builds for everyone.

## Hands-on (10–15 min)
Complete `exercise/main.tf`, `variables.tf` and `outputs.tf`: pinned `random` + `local` providers, an `environment` variable with validation, a generated name and password, a config file written to `out/`, and outputs, with the password marked sensitive.

```bash
cd tracks/infra/2-intermediate/007-terraform-basics
./check.sh                                    # structural checks (+ fmt/validate/plan if terraform is installed)
```

Then for real ([install Terraform](https://developer.hashicorp.com/terraform/install), or the open-source fork [OpenTofu](https://opentofu.org/docs/intro/install/), same commands with `tofu`):

```bash
cd exercise
terraform init && terraform plan -var-file=dev.tfvars
terraform apply -var-file=dev.tfvars && cat out/dev.env
terraform apply -var-file=dev.tfvars          # again: "No changes". That's idempotence
terraform plan -var environment=prd           # validation error, before anything changes
grep -A3 '"result"' terraform.tfstate         # the "sensitive" password, in plain text
terraform destroy -var-file=dev.tfvars
```

Done = `PASS`.

## Check yourself
1. You rename `resource "random_pet" "service"` to `"svc"`. What does the plan show, and why might that hurt with a real database?
2. `sensitive = true` is set on the password output. Is the password safe?
3. Two engineers run `terraform apply` at the same moment using local state on their laptops. What goes wrong?

<details>
<summary>Answers</summary>

1. Destroy `random_pet.service`, create `random_pet.svc`, because Terraform tracks resources by address. For a database, that means deleting it. Use a `moved { from = ... to = ... }` block (or `terraform state mv`) to rename without replacing.
2. Only from terminal output. The value is still plain text in the state file and in anything that reads it. Protect state like a secret: an encrypted remote backend with restricted access.
3. Each has a different state, so both create resources (duplicates), or each overwrites the other's changes, and neither state matches reality. Use a shared remote backend with state locking.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (providers and pinning, resources and the dependency graph, variables and outputs, state, reading plans, team and CI workflow), each with a drill
- [Terraform tutorials: Get started](https://developer.hashicorp.com/terraform/tutorials)
- [State: purpose and sensitive data](https://developer.hashicorp.com/terraform/language/state/sensitive-data)
- [Refactoring with `moved` blocks](https://developer.hashicorp.com/terraform/language/modules/develop/refactoring)

## Next
→ [008 · Helm and config management](../008-helm-and-config-management/)
