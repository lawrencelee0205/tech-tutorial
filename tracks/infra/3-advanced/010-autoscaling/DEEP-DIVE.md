# 010 · Deep dive: Autoscaling

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/replicas.py` or `exercise/hpa.yaml`. Check it with `./check.sh` (which must keep passing) plus the short `python3 -c` command given in the drill. A few drills also suggest commands for the kind cluster from lesson 005.

Contents:
1. [The HPA control loop](#1-the-hpa-control-loop)
2. [Requests, limits and utilisation](#2-requests-limits-and-utilisation)
3. [Choosing the target: headroom](#3-choosing-the-target-headroom)
4. [Scaling behaviour](#4-scaling-behaviour)
5. [Picking the signal](#5-picking-the-signal)
6. [Queue-based scaling](#6-queue-based-scaling)
7. [Bounds, nodes and downstream limits](#7-bounds-nodes-and-downstream-limits)

---

## 1. The HPA control loop

### What happens every 15 seconds
The HPA controller in `kube-controller-manager` runs a loop (every 15 s by default). For each HPA it:
1. reads the target's pods through `scaleTargetRef` and its selector,
2. fetches the metric for each pod (CPU and memory come from metrics-server via the `metrics.k8s.io` API),
3. computes `desired = ceil(current × currentMetric / targetMetric)`,
4. skips the change if the ratio is within the **tolerance** (10% by default, cluster-wide),
5. applies `behavior` (stabilisation windows and rate limits, section 4) and clamps to `[minReplicas, maxReplicas]`,
6. writes the new count to the Deployment's `scale` subresource. The Deployment controller does the rest.

### The edge cases the docs spell out
- **Pods without metrics** (just started, or metrics missing) are handled conservatively. When the result would be a scale-up, they count as 0% of the target; for a scale-down, as 100%. That stops a half-measured fleet from scaling the wrong way.
- **Pods that aren't Ready yet** are left out for CPU in a similar way. Two controller flags tune when a new pod's CPU is trusted (`--horizontal-pod-autoscaler-initial-readiness-delay`, default 30 s, and `--horizontal-pod-autoscaler-cpu-initialization-period`, default 5 min). This matters for apps that burn CPU while starting.
- **Several metrics**: the HPA computes a desired count for each and takes the **highest**.
- **The tolerance is cluster-wide** by default. Kubernetes 1.33 added an alpha, per-HPA `tolerance` field under `behavior` (behind a feature gate); check your cluster version before relying on it.

### Who owns `replicas`
Once an HPA manages a Deployment, the HPA owns `spec.replicas`. If your manifests (or Helm chart) also set `replicas`, every `kubectl apply` or GitOps sync resets it, and the HPA scales it back, so pods are created and killed for nothing. Leave `replicas` out of the manifest once the HPA exists, or set it only at creation time.

### Debugging
```bash
kubectl get hpa orders-api                 # TARGETS current/target, MINPODS, MAXPODS, REPLICAS
kubectl describe hpa orders-api            # Conditions and Events: why it did or didn't scale
kubectl top pods -l app=orders-api         # if this fails, metrics-server is the problem
```

The `Conditions` in `describe` are the fastest answer: `AbleToScale`, `ScalingActive` (false means it can't get metrics) and `ScalingLimited` (it hit min, max or a behaviour policy).

**Drill:** add `hpa_desired_multi(current, metrics, lo, hi)` to `exercise/replicas.py`, where `metrics` is a list of `(utilisation_pct, target_pct)` pairs. Apply the tolerance rule to each metric separately (within 10% means "keep `current`"), take the highest proposal, then use your `clamp`. Return `(desired, note)` like `queue_desired`. Check: `python3 -c 'import sys; sys.path.insert(0, "exercise"); import replicas as r; print(r.hpa_desired_multi(4, [(90, 60), (40, 60)], 2, 15), r.hpa_desired_multi(4, [(62, 60), (20, 60)], 2, 15))'` should print `(6, '') (4, '')`: one hot metric is enough to scale up, and one quiet metric can't scale down a busy one.

---

## 2. Requests, limits and utilisation

### Requests are a scheduling promise
`requests` are what the scheduler reserves on a node. `limits` are a ceiling enforced at run time. The two behave very differently for CPU and memory:

| | CPU | Memory |
|---|---|---|
| Over the request | allowed if the node has idle CPU | allowed if the node has free memory |
| At the limit | **throttled** (slowed down, not killed) | **OOM-killed** (container restarts) |
| Under node pressure | shares by request | pods using more than their request are evicted first |

### Quality of Service classes
- **Guaranteed**: every container has requests equal to limits for both CPU and memory. Evicted last.
- **Burstable**: at least one request or limit set. The common case.
- **BestEffort**: nothing set. Evicted first, and invisible to the HPA.

### What utilisation really means
HPA CPU utilisation is `usage / request`, not `usage / limit`, and not `usage / node`. Hence:
- No CPU request: the HPA can't compute a percentage. It shows `<unknown>` and never scales.
- A pod can sit above 100% (it's using more than it reserved). That's normal with no CPU limit.
- A multi-container pod's utilisation is summed over all containers. A busy sidecar can drive scaling. The `ContainerResource` metric type targets one named container (stable since Kubernetes 1.30).

### Common practice
- Set CPU **requests** from measured usage (around p95 under normal load).
- Many teams set **no CPU limit** for latency-sensitive services, because CFS throttling adds latency even when the node has idle CPU. Others keep limits for fairness on shared nodes. Know which you chose and why.
- Set a **memory limit**, often equal to the request, so a leak kills one container instead of destabilising the node.
- Don't run the Vertical Pod Autoscaler in auto mode on the same CPU or memory metric the HPA scales on: they fight. VPA in recommendation-only mode is a good way to find the right requests.

**Drill:** in `data/cpu.csv`, `tiny-request` has a 100m request and a 70% target. Without editing the CSV, call your `hpa_desired` with the same usage (150m), current replicas (3), target, and bounds, but requests of 100, 200 and 250 m: `python3 -c 'import sys; sys.path.insert(0, "exercise"); import replicas as r; print([r.hpa_desired(3, req, 150, 70, 2, 15) for req in (100, 200, 250)])'`. You should get 7 replicas, then 3 within tolerance, then 3. Same load, same app: only the request changed.

---

## 3. Choosing the target: headroom

### The target is spare capacity for the scale-up gap
Between "load went up" and "new pods serve traffic" there's a gap: metrics scrape and averaging (around 15 to 60 s), the HPA loop (15 s), scheduling, maybe a new **node** (one to several minutes), image pull, app start and readiness probes. During that gap the existing pods take all the extra load.

A rough rule: if traffic can grow by a factor `g` during the gap, the target should be at most about `1 / g`:

| Growth during the gap | Max sensible target |
|---|---|
| +25% | ~80% |
| +50% | ~66% |
| +100% (traffic doubles) | ~50% |

So a slow-starting JVM service with spiky traffic needs a lower target than a Go service that is ready in 2 seconds.

### Shrink the gap instead
Raising the target saves money only if the gap is small. Ways to shrink it:
- faster start: smaller images, lazy initialisation, pre-pulled images on nodes,
- accurate **readiness probes** (not ready until it can really serve), plus a `startupProbe` for slow starters so liveness doesn't kill them,
- spare node capacity (low-priority "balloon" pods that are evicted when real pods need room),
- scheduled scaling for known peaks (raise `minReplicas` before the 9 a.m. rush).

### High utilisation hurts latency before 100%
Queueing theory: as a server's utilisation approaches 100%, waiting time grows sharply, not linearly. That's another reason to target 50 to 70% for latency-sensitive services, while batch workers can run near 100%.

**Drill:** see how the target changes the spike response. Run `python3 -c 'import sys; sys.path.insert(0, "exercise"); import replicas as r; print([r.hpa_desired(4, 500, 450, t, 2, 15)[1] for t in (50, 60, 70)])'` and expect `[8, 6, 6]`. Then set `averageUtilization` in `exercise/hpa.yaml` to the value you'd pick for a service that takes 90 s to become ready, write the reason in a YAML comment, and run `./check.sh` (it accepts 40 to 85).

---

## 4. Scaling behaviour

### `behavior` in `autoscaling/v2`
```yaml
behavior:
  scaleUp:
    stabilizationWindowSeconds: 0
    selectPolicy: Max                 # Max (default), Min, or Disabled
    policies:
      - type: Percent                 # at most +100% ...
        value: 100
        periodSeconds: 30             # ... per 30 s
      - type: Pods                    # or at most +4 pods per 30 s
        value: 4
        periodSeconds: 30
  scaleDown:
    stabilizationWindowSeconds: 300
    policies:
      - type: Percent
        value: 20
        periodSeconds: 60
```

### How each part works
- **Policies** limit how much can change within `periodSeconds`. With several policies, `selectPolicy: Max` uses whichever allows the **bigger** change, `Min` the smaller, and `Disabled` turns off scaling in that direction entirely.
- **Stabilisation window**: the HPA remembers its recommendations over the window. For scale-down it uses the **highest** recommendation in the window, so a 5-minute dip doesn't remove pods. For scale-up it uses the lowest.
- `Percent` and `Pods` policies complement each other. 100% of 2 pods is only 2 pods, while "+4 pods" helps small deployments grow quickly from a low base.

### Defaults if you omit `behavior`
- scaleUp: no stabilisation, and the larger of +100% or +4 pods per 15 s.
- scaleDown: a 300 s stabilisation window, then up to 100% per 15 s, so after five quiet minutes it can drop straight to `minReplicas`.

### Typical shapes

| Workload | Up | Down |
|---|---|---|
| Web API with spikes | fast: window 0, +100% / 30 s | slow: window 300 s, −10 to 20% / min |
| Expensive-to-start (JVM, ML models) | fast, plus a lower target | very slow, or `selectPolicy: Disabled` overnight |
| Batch workers | fast | fast (idle workers are pure cost) |

Flapping, where the count goes up and down every few minutes, almost always means the scale-down window is too short or the target sits right at a load step.

**Drill:** add the `Pods` policy (`value: 4`, `periodSeconds: 30`) and `selectPolicy: Max` to `scaleUp` in `exercise/hpa.yaml`, and run `./check.sh`. Then add `scale_up_cap(current, percent, pods)` to `exercise/replicas.py`, returning the most replicas allowed after one period under `selectPolicy: Max` (`max(current + current * percent // 100, current + pods)`). Check: `python3 -c 'import sys; sys.path.insert(0, "exercise"); import replicas as r; print(r.scale_up_cap(2, 100, 4), r.scale_up_cap(10, 100, 4))'` should print `6 20`. Which policy wins at small sizes, and which at large?

---

## 5. Picking the signal

### Metric types in `autoscaling/v2`

| `type` | Source | Example |
|---|---|---|
| `Resource` | metrics-server, per pod | CPU or memory utilisation |
| `ContainerResource` | metrics-server, one container | CPU of `app`, ignoring sidecars |
| `Pods` | custom metrics API, averaged per pod | `http_requests_per_second` |
| `Object` | custom metrics API, one Kubernetes object | requests/s on an Ingress |
| `External` | external metrics API, not tied to an object | queue depth in a cloud queue |

`Pods`, `Object` and `External` need an adapter that implements the custom or external metrics API, for example the Prometheus Adapter, or KEDA (which runs its own metrics server and creates the HPA for you).

### Matching signal to bottleneck
- **CPU-bound** (JSON encoding, image resizing, crypto): CPU utilisation works well.
- **I/O-bound** (waiting on a DB or another service): CPU stays low while latency climbs. Scale on requests per second per pod, or on in-flight requests. Little's law helps size it: `in-flight = arrival rate × latency`. At 400 req/s and 250 ms latency there are 100 requests in flight; if one pod handles 20 concurrently, you need 5 pods.
- **Memory**: rarely a good scaling signal. Many runtimes don't give memory back, so the HPA scales up and never down.
- **Queue workers**: backlog and lag (section 6).

Adding pods only helps if the bottleneck is in the pods. If the DB is saturated, more API pods make it worse.

### When a metric is missing
With several metrics, if one can't be fetched, the HPA still scales **up** when the available metrics ask for it, but it won't scale **down**. A broken adapter therefore shows up as "never scales in", which is a slow, silent cost leak. Alert on the HPA's `ScalingActive` condition.

**Drill:** add a second entry to `spec.metrics` in `exercise/hpa.yaml`: a `Pods` metric named `http_requests_per_second` with `target: {type: AverageValue, averageValue: "50"}`. Run `./check.sh` (with `kubeconform` installed it also validates the schema). If you apply it on kind without a metrics adapter, `kubectl describe hpa orders-api` shows the second metric failing while CPU scaling keeps working, which is the "missing metric" rule above.

---

## 6. Queue-based scaling

### The formula, and why it has two parts
```
replicas = ceil( (arrivals/s + backlog / target_drain_s) / per_pod_throughput/s )
```
The first part keeps up with new work. The second clears what's already waiting within the time you promised. Without the second part, a backlog never shrinks: you only match the inflow.

### How long the backlog really takes
With `n` pods, spare capacity for the backlog is `n × per_pod − arrivals`. If that's zero or negative, the backlog grows forever:

```
drain_time = backlog / (n × per_pod − arrivals)      (infinite if capacity ≤ arrivals)
```

`flood` at the 40-pod cap: `500,000 / (40 × 20 − 400) = 1,250 s`, about 21 minutes, against a 600 s target.

### KEDA
KEDA reads a source (RabbitMQ, Kafka lag, SQS, Redis lists, a Prometheus query, cron and many more) and drives an HPA. It can scale to and from zero, which a plain HPA can't by default.

```yaml
apiVersion: keda.sh/v1alpha1
kind: ScaledObject
metadata:
  name: orders-worker
spec:
  scaleTargetRef:
    name: orders-worker          # a Deployment
  minReplicaCount: 0
  maxReplicaCount: 40
  triggers:
    - type: prometheus
      metadata:
        serverAddress: http://prometheus.monitoring:9090
        query: sum(orders_queue_depth)
        threshold: "100"         # target backlog per replica
```

The threshold is a per-replica target: desired is roughly `ceil(metric / threshold)`. That's simpler than the lesson's formula, so choose the threshold from `per_pod_throughput × target_drain_s`.

### Gotchas
- **Scale to zero costs a cold start.** The first message waits for a pod to start. Fine for a nightly job, bad for a payment queue with a 1-second expectation.
- **Scale-down kills workers mid-message.** Workers must handle `SIGTERM`: stop taking new messages, finish or hand back the current one, and exit within `terminationGracePeriodSeconds`.
- **Per-pod throughput isn't constant.** It drops when the downstream DB slows, so a fixed formula over-promises exactly when it matters.

**Drill:** add `drain_seconds(depth, arrivals_per_s, per_pod_per_s, replicas)` to `exercise/replicas.py`, returning `math.inf` when capacity doesn't exceed arrivals. Check: `python3 -c 'import sys; sys.path.insert(0, "exercise"); import replicas as r; print(r.drain_seconds(500000, 400, 20, 40), r.drain_seconds(500000, 400, 20, 20), round(r.drain_seconds(36000, 50, 20, 9)))'` should print `1250.0 inf 277`. The last one is `backlog` at the 9 replicas your `queue_desired` picks: under its 300 s target, as intended.

---

## 7. Bounds, nodes and downstream limits

### Pods need nodes
The HPA creates pods; it doesn't create nodes. If the cluster is full, new pods sit in `Pending` until a node autoscaler acts:
- **Cluster Autoscaler** adds nodes from predefined node groups when pods are unschedulable, and removes nodes that are underused (by default, below 50% of requests for 10 minutes) when their pods fit elsewhere.
- **Karpenter** chooses instance types to fit the pending pods directly, and consolidates by replacing nodes with cheaper or fewer ones.

New nodes take minutes, not seconds. Include that in your headroom (section 3).

### Picking `maxReplicas` on purpose
Work backwards from what can break:
- **Database connections**: `maxReplicas × pool_size` must fit in the DB's limit (PostgreSQL's default `max_connections` is 100), leaving room for migrations, admin tools and other services. Or put a pooler such as PgBouncer in between.
- **Rate limits** on downstream APIs, licences, IP addresses in the subnet.
- **Budget**: `maxReplicas × hourly cost` is your worst-case bill during an attack or a retry storm.

Alert when an HPA sits at `maxReplicas` for more than a few minutes (`ScalingLimited`): either the cap is too low or something is wrong upstream.

### Keep replicas up during voluntary disruptions
Node drains (upgrades, Cluster Autoscaler scale-down, Karpenter consolidation) evict pods. A **PodDisruptionBudget** limits how many can be down at once:

```yaml
apiVersion: policy/v1
kind: PodDisruptionBudget
metadata:
  name: orders-api
spec:
  maxUnavailable: 1
  selector:
    matchLabels:
      app: orders-api
```

Avoid `minAvailable` equal to the replica count or `maxUnavailable: 0`: drains then block forever and node upgrades stall.

**Drill:** append the PodDisruptionBudget above to `exercise/hpa.yaml` as a third YAML document and run `./check.sh` (`check.py` ignores it; `kubeconform` validates it). Then work out `maxReplicas` for this case and write it as a comment next to `maxReplicas`: PostgreSQL `max_connections` of 100, 10 reserved for admin and migrations, and a pool of 6 connections per pod. Your number should be 15: does the current `maxReplicas` match?

---

## Further reading
- [Kubernetes: Horizontal Pod Autoscaling](https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale/) and [HPA walkthrough](https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale-walkthrough/)
- [Kubernetes: Resource management for pods and containers](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/)
- [Kubernetes: Pod Quality of Service classes](https://kubernetes.io/docs/concepts/workloads/pods/pod-qos/)
- [Kubernetes: Disruptions and PodDisruptionBudgets](https://kubernetes.io/docs/concepts/workloads/pods/disruptions/)
- [KEDA documentation](https://keda.sh/docs/latest/) and [scalers](https://keda.sh/docs/latest/scalers/)
- [Cluster Autoscaler FAQ](https://github.com/kubernetes/autoscaler/blob/master/cluster-autoscaler/FAQ.md)
- [Karpenter](https://karpenter.sh/)

Back to [the lesson](README.md).
