# 010 · Autoscaling

> Track: `infra` · Level: advanced · Time: ~30 min

## Why it matters (2 min)
Traffic isn't flat. Autoscaling adds capacity when load rises and removes it when load falls, so you pay for what you use and survive the spike. Misconfigure it and it does nothing (no CPU requests), flaps every minute, scales too slowly to help, or scales to 200 pods and takes down your database. Picking the signal, target and bounds requires knowing your bottleneck, your start-up time and your budget.

## Core concepts (8–10 min)

**Horizontal Pod Autoscaler (HPA) maths:**

```
utilisation     = avg CPU usage per pod / requests.cpu        (300m / 500m = 60%)
desiredReplicas = ceil( currentReplicas × utilisation / target )
                  - skipped if within ±10% of target (tolerance, avoids flapping)
                  - clamped to [minReplicas, maxReplicas]
```

Example: 4 pods at 90% with target 60% → `ceil(4 × 90/60) = 6`.

**Requests drive everything.**
- No `requests.cpu` → the HPA shows `<unknown>` and never scales.
- Requests set too low → utilisation looks huge (150% on a 100m request) and you over-scale.
- Requests set too high → you under-scale and waste node capacity.

Right-size requests from real usage first (lesson 012), then autoscale.

**Target = headroom.** At 60% target, each pod has ~40% spare to absorb a spike while new pods take 30–90s to start (image pull + boot + readiness). A slow-starting app needs a lower target.

**`behavior`** shapes the reaction. Scale **up** fast (stabilisation 0s, but cap at e.g. +100% per 30s). Scale **down** slowly (a 300s window), because removing pods you need again in a minute is worse than paying for them a bit longer.

**Pick the right signal:**

| Workload | Scale on | Tool |
|---|---|---|
| CPU-bound web API | CPU utilisation | HPA |
| I/O-bound API (waits on DB) | requests/s per pod, latency | HPA + custom metrics (Prometheus adapter) |
| Queue workers | queue depth / lag | [KEDA](https://keda.sh/) (can scale to zero) |
| Not enough nodes for pods | pending pods | Cluster Autoscaler / Karpenter |

**Queue-based sizing:** workers must keep up with arrivals *and* drain the backlog within a target time:

```
replicas = ceil( (arrivals/s + queue_depth / target_drain_s) / per_pod_throughput/s )
```

**`maxReplicas` is a safety limit.** Downstream limits (DB connections: 15 pods × pool 20 = 300 connections), cost, and the blast radius of a retry storm or bot attack all argue for a deliberate cap.

## Hands-on (10–15 min)
1. Complete `exercise/replicas.py` (`clamp`, `hpa_desired`, `queue_desired`) so its output for `data/cpu.csv` and `data/queue.csv` matches `expected.txt`. Work out `spike` and `viral` on paper first.
2. Fix `exercise/hpa.yaml`: add CPU requests, point the HPA at the Deployment, set sane bounds, the CPU target, and scale-up/down behaviour.

```bash
cd tracks/infra/3-advanced/010-autoscaling
python3 exercise/replicas.py data/cpu.csv data/queue.csv
./check.sh
```

On the kind cluster from lesson 005 (needs [metrics-server](https://github.com/kubernetes-sigs/metrics-server); on kind add `--kubelet-insecure-tls` to its args):

```bash
kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml
kubectl apply -f exercise/hpa.yaml      # swap the image for one that exists, e.g. registry.k8s.io/hpa-example
kubectl get hpa orders-api -w           # TARGETS column: current/target
```

Done = `PASS`.

## Check yourself
1. `kubectl get hpa` shows `TARGETS: <unknown>/60%`. Name two likely causes.
2. In `tiny-request`, CPU usage is only 150m per pod, yet the HPA wants 7 pods. What's the real fix?
3. The `flood` scenario hits `maxReplicas` 40. How long until the backlog is gone, and what would you do?

<details>
<summary>Answers</summary>

1. The pods have no `requests.cpu`, or metrics-server isn't installed or working (`kubectl top pods` fails). A typo'd `scaleTargetRef` also shows up in `kubectl describe hpa`.
2. The 100m request is unrealistically low, so 150m looks like 150% utilisation. Set requests from observed usage (e.g. p95 ≈ 200m) and the HPA behaves sensibly with fewer, properly sized pods.
3. 40 pods × 20/s = 800/s capacity; 400/s go to new arrivals, so the backlog drains at 400/s: 500,000 / 400 = 1,250 s ≈ 21 min. Decide whether that's acceptable. If not, raise the cap (checking that the database can take it), make each worker faster, or shed or deprioritise load.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (the HPA loop, requests and utilisation, target headroom, scaling behaviour, picking the signal, queue-based scaling, bounds and node autoscaling), each with a drill
- [Kubernetes: Horizontal Pod Autoscaling (algorithm details)](https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale/#algorithm-details)
- [KEDA scalers](https://keda.sh/docs/latest/scalers/)
- [Karpenter](https://karpenter.sh/)

## Next
→ [011 · Security and secrets](../011-security-and-secrets/)
