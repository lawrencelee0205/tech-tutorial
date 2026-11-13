# 007 · Deep dive: Terraform basics

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/` you can check with `./check.sh` (plus `terraform plan` or `terraform test` where noted). Everything uses the local-only `random` and `local` providers, so nothing touches a cloud account.

Contents:
1. [Providers and version pinning](#1-providers-and-version-pinning)
2. [Resources, references and the dependency graph](#2-resources-references-and-the-dependency-graph)
3. [Variables, validation, locals and outputs](#3-variables-validation-locals-and-outputs)
4. [State](#4-state)
5. [Reading a plan](#5-reading-a-plan)
6. [The workflow in a team and in CI](#6-the-workflow-in-a-team-and-in-ci)

---

## 1. Providers and version pinning

### What a provider is
Terraform itself knows nothing about AWS, files or random numbers. A **provider** is a separate plugin binary that maps resource types (`random_pet`, `local_file`, `aws_s3_bucket`) to API calls. `terraform init` reads `required_providers`, downloads the matching plugins into `.terraform/providers/`, and records what it chose.

```hcl
terraform {
  required_version = ">= 1.5.0"          # the Terraform CLI itself

  required_providers {
    random = {
      source  = "hashicorp/random"       # <namespace>/<type> on registry.terraform.io
      version = "~> 3.6"
    }
  }
}
```

The local name (`random`) is the prefix of the resource types. The `source` says where to download it from. A `provider "random" {}` block is only needed when the provider takes configuration (region, credentials); `random` and `local` need none.

### Version constraint operators

| Constraint | Allows | Typical use |
|---|---|---|
| `"= 3.6.2"` or `"3.6.2"` | exactly that version | rarely; makes upgrades a chore |
| `">= 3.6"` | anything newer, including 4.0 | `required_version` in reusable modules |
| `"~> 3.6"` | `>= 3.6, < 4.0` | root modules: new features, no major bump |
| `"~> 3.6.0"` | `>= 3.6.0, < 3.7.0` | patch releases only |
| `">= 3.6, < 3.9"` | a range | working around a known-bad release |

`~>` ("pessimistic") lets only the **rightmost** given component grow. That's why `~> 3.6` and `~> 3.6.0` mean different things.

### The lock file
`.terraform.lock.hcl` records, per provider, the exact `version` chosen, the `constraints` it had to satisfy, and checksums (`hashes`) of the plugin packages. On the next `init`, Terraform reuses the locked version even if a newer one matches the constraint. So:

- **Commit the lock file.** Everyone, and CI, then runs the same provider build.
- `terraform init -upgrade` is the explicit "pick the newest allowed version" step. It shows up as a lock-file diff you can review.
- The hashes are checked on download. If a teammate runs on macOS and CI on Linux, lock all platforms up front, or `init` in CI may fail on a missing checksum: `terraform providers lock -platform=linux_amd64 -platform=darwin_arm64`.
- The lock file covers providers only, not modules. Pin module versions in their `version` argument.

### Gotchas
- **No constraint at all** means "latest". A new major release with breaking schema changes can then land on whoever runs `init -upgrade` next.
- **`required_version` too strict** (`= 1.9.3`) forces every engineer and CI image onto one patch release. `>= 1.5.0` plus a version manager (tfenv, mise, asdf) is the usual balance.
- **Providers are code you run** with your cloud credentials. Use well-known sources and keep the lock file's hashes.

**Drill:** in `exercise/`, run `terraform init`, then open `.terraform.lock.hcl` and find the `version` and `constraints` lines for `random`. Run `terraform providers` to see the requirement tree. Now change the `random` constraint to `"~> 2.0"` and run `terraform init` again: read the error about the locked version not matching. Put `~> 3.6` back, run `./check.sh`, and confirm `PASS`.

---

## 2. Resources, references and the dependency graph

### Addresses
Every resource has an **address**: `<type>.<name>`, such as `random_pet.service`. Terraform tracks objects by address, not by what they're called in the real world. Rename the address and Terraform sees "one deleted, one new" (section 4 shows the fix).

### References create the graph
```hcl
resource "local_file" "config" {
  content = "SERVICE_NAME=${random_pet.service.id}\n"   # reference
  # ...
}
```
Because `local_file.config` reads `random_pet.service.id`, Terraform creates the pet first and destroys it last. It builds a dependency graph from all such references and walks it in parallel (10 operations at once by default, `-parallelism=n`). `terraform graph` prints the graph in DOT format.

Use `depends_on` only for dependencies Terraform can't see, for example "this VM needs that IAM policy attached before it boots", where nothing in the VM's arguments mentions the policy. Over-using it makes plans more conservative and slower.

### Known after apply
Some attributes don't exist until the resource is created: a random ID, a cloud-assigned IP. In a plan they show as `(known after apply)`. Anything computed from them is also unknown at plan time. That's why the plan for a fresh `exercise/` can't show you the service name.

### Many copies: `count` vs `for_each`

```hcl
# count: indexed by position
resource "random_pet" "by_count" {
  count  = length(var.components)       # var.components is a list
  prefix = var.components[count.index]
}

# for_each: indexed by key
resource "random_pet" "by_key" {
  for_each = toset(var.components)      # set of strings, or a map
  prefix   = each.key
}
```

| | `count` | `for_each` |
|---|---|---|
| Address | `random_pet.by_count[0]` | `random_pet.by_key["api"]` |
| Remove the first item | every later index shifts, so they get **replaced** | only that key is destroyed |
| Use for | "N identical copies", or `count = var.enabled ? 1 : 0` | anything with an identity |

Prefer `for_each` for real resources. With `count`, deleting `"api"` from `["api", "worker", "billing"]` re-numbers `worker` and `billing`, and Terraform replaces them.

### `lifecycle`
```hcl
lifecycle {
  create_before_destroy = true          # replacement: build the new one first
  prevent_destroy       = true          # plan fails if this would be destroyed
  ignore_changes        = [tags]        # someone else manages this attribute
  replace_triggered_by  = [random_pet.service]   # Terraform 1.2+
}
```

`create_before_destroy` matters for anything serving traffic, but the new object must be able to coexist with the old one. A fixed, unique name can't exist twice.

**Drill:** add `variable "components"` (type `set(string)`, default `["api", "worker"]`) and a `resource "random_pet" "component"` with `for_each = var.components` and `prefix = each.key`. Add a line `COMPONENTS=${join(",", [for p in random_pet.component : p.id])}` to the `local_file.config` content. Run `./check.sh`, then `terraform apply -var-file=dev.tfvars`. Remove `"api"` from the default and run `terraform plan -var-file=dev.tfvars`: only `random_pet.component["api"]` should be destroyed (plus the config file, whose content changed).

---

## 3. Variables, validation, locals and outputs

### Types
```hcl
variable "replicas" {
  type        = number
  default     = 2
  description = "How many instances to run."
  nullable    = false            # passing null is an error instead of "use null"
}

variable "alerts" {
  type = object({
    email   = string
    channel = optional(string, "#ops")   # optional() with a default: Terraform 1.3+
  })
}
```
Types: `string`, `number`, `bool`, `list(T)`, `set(T)`, `map(T)`, `object({...})`, `tuple([...])`, and `any`. Terraform converts where it safely can (`"3"` to `3` for a `number`), and fails at plan time where it can't.

### Where values come from (later wins)
1. `default` in the `variable` block
2. `TF_VAR_<name>` environment variables
3. `terraform.tfvars`, then `terraform.tfvars.json`
4. `*.auto.tfvars` / `*.auto.tfvars.json`, in lexical file-name order
5. `-var` and `-var-file` on the command line, in the order given

A variable with no default and no value makes Terraform prompt for it. In CI, always pass `-input=false`, so a missing value fails instead of hanging.

### Validation
```hcl
validation {
  condition     = contains(["dev", "staging", "prod"], var.environment)
  error_message = "environment must be one of: dev, staging, prod."
}
validation {
  condition     = can(regex("^[a-z][a-z0-9-]{1,20}$", var.environment))
  error_message = "lowercase letters, digits and dashes only."
}
```
You can have several `validation` blocks. `can(expr)` turns "this expression errors" into `false`, which is handy with `regex`. Before Terraform 1.9, a condition could only refer to its own variable. Since 1.9 it can also refer to other variables and objects. For checks on resources, Terraform 1.2+ has `precondition` and `postcondition` inside `lifecycle`.

### Locals
`locals` are named expressions, computed once and used many times. Use them to avoid repeating a derived value:

```hcl
locals {
  name_prefix = "${var.environment}-orders"
  is_prod     = var.environment == "prod"
}
# usage: local.name_prefix, local.is_prod
```
Rule of thumb: a **variable** is something a caller may change, a **local** is something derived that nobody should override.

### Outputs and `sensitive`
Outputs are the module's return values. They print after `apply`, and `terraform output` reads them back from state. `sensitive = true` hides a value in plan and apply output only:

| Command | Shows a sensitive output? |
|---|---|
| `terraform apply` / `terraform output` | no, prints `<sensitive>` |
| `terraform output -raw db_password` | **yes** |
| `terraform output -json` | **yes** |
| `terraform.tfstate` | **yes**, in plain text |

If an output references a sensitive value (like `random_password.db.result`) without `sensitive = true`, Terraform refuses to plan. That's a guard rail, not encryption. `nonsensitive()` removes the marking; reviewers should question every use of it.

**Drill:** add a `variable "log_level"` (string, default `"info"`, `nullable = false`) with a validation that only allows `debug`, `info`, `warn` or `error`, and add `LOG_LEVEL=${var.log_level}` to the config file. Run `./check.sh`. Then see precedence in action: `TF_VAR_replicas=5 terraform plan -var-file=dev.tfvars` still plans `REPLICAS=1` (the file beats the environment variable), while `terraform plan -var-file=dev.tfvars -var replicas=5` plans `REPLICAS=5`. Finally `terraform plan -var-file=dev.tfvars -var log_level=verbose` should fail with your message.

---

## 4. State

### What is in it
`terraform.tfstate` is JSON. For every resource address it stores the real object's ID and all its attributes, as last seen. It also has a `serial` (incremented on every write) and a `lineage` (a random ID for this state's history), so Terraform can refuse to overwrite a newer state with an older one. Each write keeps the previous copy in `terraform.tfstate.backup`.

Terraform uses state to answer "what did I create, and what does it look like now?" Without it, Terraform can't tell its objects from anyone else's.

### Remote backends
Local state on a laptop fails as soon as two people or a CI job touch the same infrastructure. A remote backend gives one shared copy, with locking:

```hcl
terraform {
  backend "s3" {
    bucket       = "acme-tfstate"                    # versioned, encrypted, private bucket
    key          = "orders/dev/terraform.tfstate"
    region       = "eu-west-1"
    encrypt      = true
    use_lockfile = true    # S3-native locking (Terraform 1.10+); older setups used a DynamoDB table
  }
}
```

(This is an illustration. Don't add it to the exercise: it needs a real AWS account.)

- The `backend` block can't use variables. Pass per-environment settings with `terraform init -backend-config=dev.s3.tfbackend`.
- Turn on **bucket versioning**. It's your undo button for a corrupted or wrongly pushed state.
- Changing backends: `terraform init -migrate-state` copies state across.
- If a run crashes while holding the lock, `terraform force-unlock <LOCK_ID>` releases it. Make sure nobody is actually running first.

### State holds secrets
Every attribute is stored, including `random_password.db.result`, database passwords returned by cloud APIs, and private keys. Treat the state file like the most sensitive secret it contains: encrypted at rest, narrow read access, never in git. Ways to shrink the problem:
- Let the cloud generate and keep the secret (for example, a managed database feature that stores its master password in a secret manager), so Terraform never sees it.
- Terraform 1.10+ supports **ephemeral** values that are never written to state or plan files, and 1.11+ adds write-only resource arguments for passing them to providers that support it.
- OpenTofu (1.7+) can encrypt state and plan files client-side.

### State commands

| Command | Use it to |
|---|---|
| `terraform state list` | see every address Terraform manages |
| `terraform state show <addr>` | see the recorded attributes of one object |
| `terraform state mv <from> <to>` | rename an address without destroying (prefer a `moved` block) |
| `terraform state rm <addr>` | forget an object without destroying it (prefer a `removed` block, 1.7+) |
| `import { to = <addr>, id = "..." }` | adopt an existing real object (block form: 1.5+) |
| `terraform plan -refresh-only` | show drift between state and reality, change nothing |

The block forms (`moved`, `import`, `removed`) are better than the CLI commands because they go through code review and a normal plan.

```hcl
moved {
  from = random_pet.service
  to   = random_pet.svc
}
```

### Drift
If someone changes or deletes a real object outside Terraform, the next plan's refresh notices. It shows an "Objects have changed outside of Terraform" note, then plans to put things back to what the code says. That's usually right, but read it: maybe the manual change was an emergency fix that the code should now adopt.

**Drill:** `terraform apply -var-file=dev.tfvars`, then `terraform state list` and `terraform state show random_pet.service`. Note the `serial` in `terraform.tfstate`. Delete `out/dev.env` by hand and run `terraform plan -var-file=dev.tfvars`: Terraform should plan to create `local_file.config` again. Apply, and check that `serial` went up. Then, in a scratch copy (`cp -r exercise /tmp/tf-moved`, including its state), rename `random_pet "service"` to `"svc"` everywhere, run `terraform plan -var-file=dev.tfvars` and read the destroy/create. Add the `moved` block above and plan again: it should say the resource "has moved". Your real `exercise/` is unchanged, so `./check.sh` still passes.

---

## 5. Reading a plan

### Symbols

| Symbol | Meaning | Ask yourself |
|---|---|---|
| `+` | create | is the cost and naming right? |
| `~` | update in place | is this attribute safe to change live? |
| `-/+` | destroy, then create (replace) | **is data lost? is there downtime?** |
| `+/-` | create, then destroy (`create_before_destroy`) | can both exist at once? |
| `-` | destroy | was this intended? |
| `<=` | read a data source | usually harmless |

The summary line, `Plan: 2 to add, 0 to change, 1 to destroy.`, is the first thing to read. Any number in "to destroy" deserves a reason.

### Why things get replaced
Each provider decides which attributes can be updated in place and which **force replacement**. The plan marks them with `# forces replacement`. In this lesson:
- All `random_pet` arguments force replacement, so changing `prefix` (the environment) gives you a new name.
- `local_file` can't update in place, so changing its content or `filename` replaces it.

In real clouds, the classic surprises are a database's engine or storage type, a subnet's CIDR, or a resource's name. Search the plan for `forces replacement` before you approve.

### Saved plans
```bash
terraform plan -var-file=dev.tfvars -out=tfplan   # save exactly what was reviewed
terraform show tfplan                             # human-readable again
terraform show -json tfplan > plan.json           # for policy tools (OPA/conftest, etc.)
terraform apply tfplan                            # applies that plan, no prompt
```
Applying a saved plan guarantees you apply what you reviewed. If the state changed since, Terraform refuses the stale plan. A plan file contains the planned values, including sensitive ones, so treat it like state.

### Guard rails
- `lifecycle { prevent_destroy = true }` makes any plan that would destroy the resource fail. It only protects while the block is in the code: deleting the whole resource block deletes the guard too.
- `-target=<addr>` limits a plan to part of the graph. It exists for emergencies. Routine use leaves the state out of step with the code.
- `-replace=<addr>` forces one object to be rebuilt (it replaced the old `terraform taint`).

**Drill:** after an `apply` with `dev.tfvars`, change `replicas` to `2` in `exercise/dev.tfvars` and run `terraform plan -var-file=dev.tfvars`: find the `-/+` and `# forces replacement` on `local_file.config`, and confirm `random_password.db` is untouched. Then add `lifecycle { prevent_destroy = true }` to `random_pet.service` and run `terraform plan -var environment=staging -var replicas=2`. It must fail, because a new prefix replaces the pet. Run `./check.sh` (it plans from empty state, so the guard doesn't trigger) and decide whether you want to keep the guard.

---

## 6. The workflow in a team and in CI

### The pipeline
```
pull request:  fmt -check → init → validate → plan -out=tfplan → post plan to the PR
merge:         apply tfplan (the reviewed plan) → notify
```

```bash
terraform fmt -check -recursive        # fails on unformatted files
terraform init -input=false
terraform validate                     # syntax, types, references (no API calls)
terraform plan -input=false -out=tfplan -detailed-exitcode
#   exit code 0 = no changes, 1 = error, 2 = changes present
```

`-detailed-exitcode` turns "is there drift?" into an exit code, which is handy for a nightly drift-detection job.

### Environments: directories or workspaces
- **One directory per environment** (`envs/dev`, `envs/prod`) calling a shared module, each with its own backend `key`. Explicit, easy to give different permissions, the common choice.
- **Workspaces** (`terraform workspace new staging`): one config, several states. `terraform.workspace` holds the current name. Easy to forget which one you're in, and all environments share the same credentials.

### Testing modules
Terraform 1.6+ has a built-in test framework. Files ending in `.tftest.hcl` hold `run` blocks that plan or apply the module and assert on the result. Whatever the runs created is destroyed when the test file finishes.

```hcl
# tests/defaults.tftest.hcl
variables {
  environment = "dev"
  replicas    = 1
}

run "rejects_unknown_environment" {
  command = plan
  variables {
    environment = "prd"
  }
  expect_failures = [var.environment]   # pass only if this validation fails
}
```

Static analysis tools add more: `tflint` (provider-specific mistakes), and `trivy config` or `checkov` (security misconfigurations).

### OpenTofu
OpenTofu is the open-source fork created after HashiCorp changed Terraform's license in 2023. For this lesson, `tofu` is a drop-in replacement for `terraform`. The two have diverged in newer features since, so pick one per codebase.

**Drill:** create `exercise/tests/defaults.tftest.hcl` with the file above. Add a second run that uses the default `apply` command and asserts `startswith(random_pet.service.id, "dev-")` (`startswith` needs Terraform 1.5+) and `strcontains(local_file.config.content, "REPLICAS=1")`. Run `terraform init` then `terraform test` from `exercise/`: both runs should pass, and `out/` should be cleaned up afterwards. `./check.sh` still passes (it ignores `.tftest.hcl` files).

---

## Further reading
- [Terraform language documentation](https://developer.hashicorp.com/terraform/language)
- [Version constraints](https://developer.hashicorp.com/terraform/language/expressions/version-constraints) and [the dependency lock file](https://developer.hashicorp.com/terraform/language/files/dependency-lock)
- [State](https://developer.hashicorp.com/terraform/language/state) and [sensitive data in state](https://developer.hashicorp.com/terraform/language/state/sensitive-data)
- [Refactoring with `moved` blocks](https://developer.hashicorp.com/terraform/language/modules/develop/refactoring)
- [Terraform tests](https://developer.hashicorp.com/terraform/language/tests)
- [OpenTofu documentation](https://opentofu.org/docs/)

Back to [the lesson](README.md).
