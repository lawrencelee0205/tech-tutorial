# Infra track (shell, Docker, Kubernetes, Terraform)

**Goal:** be able to ship, run, observe and pay for your own services, from a Linux shell to a Kubernetes cluster.

Production debugging, reliability and cost trade-offs need context about *your* system. That's why operations skill is hard to hand to an AI.

## Setup

- Every `check.sh` needs only bash and `python3` (stdlib) and runs offline: no cluster, no cloud account. Shared helpers live in `lib/checklib.py`.
- Lessons 001–004: bash and Docker (004 also uses `dig`, `curl`, `openssl` for the hands-on).
- Lesson 005+: [kind](https://kind.sigs.k8s.io/) and `kubectl`; 007: [Terraform](https://developer.hashicorp.com/terraform/install); 008: [Helm](https://helm.sh/docs/intro/install/). These are for the hands-on. If a tool is installed, `check.sh` also runs it (e.g. `terraform validate`, `helm lint`), otherwise it prints `SKIP <tool> not installed`.

## Running a lesson

Each lesson has a `check.sh`:

```bash
cd tracks/infra
./1-beginner/001-linux-shell-essentials/check.sh              # your exercise
./1-beginner/001-linux-shell-essentials/check.sh --solution   # the reference solution
```

## Lessons
See the Infra section of [ROADMAP.md](../../ROADMAP.md#infra-shell-docker-kubernetes-terraform).
