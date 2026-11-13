# 005 · Deep dive: Kubernetes basics on kind

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/app.yaml`. `./check.sh` must still print `PASS` (no cluster needed). Each drill also gives an offline check and, optionally, what to try on a kind cluster.

The offline checks use a small helper that prints one field of your manifest with the track's own YAML loader. Define it once in your shell, from the lesson folder:

```bash
q() { python3 -c 'import sys; sys.path.insert(0, "../../lib"); from checklib import load_yaml_all, find_kind, get; d = find_kind(load_yaml_all("exercise/app.yaml"), sys.argv[1])[int(sys.argv[2])]; print(get(d, sys.argv[3]))' "$@"; }
q Deployment 0 spec.replicas     # kind, index among objects of that kind, dotted path
```

Contents:
1. [Pods, Deployments and rollouts](#1-pods-deployments-and-rollouts)
2. [Services, labels and endpoints](#2-services-labels-and-endpoints)
3. [Probes](#3-probes)
4. [Resources and QoS](#4-resources-and-qos)
5. [The kubectl workflow](#5-the-kubectl-workflow)

---

## 1. Pods, Deployments and rollouts

### Controllers and desired state
You never run pods directly in production. You declare **desired state** (a Deployment with 2 replicas of a template) and controllers keep reconciling reality towards it:

- The **Deployment** controller creates one **ReplicaSet** per version of the pod template.
- The **ReplicaSet** controller makes sure exactly N pods with its labels exist, creating or deleting pods as needed.
- The **scheduler** picks a node for each new pod; the node's **kubelet** starts its containers.

Delete a pod and the ReplicaSet notices one is missing and creates a new one, with a new name and a new IP. That is the "self-healing" in the lesson's hands-on, and why nothing should depend on a pod's IP.

### What triggers a rollout
Only changes to `spec.template` create a new ReplicaSet: a new image, env var, probe or label on the pod. Changing `replicas` just scales the current ReplicaSet. `kubectl rollout history deploy/hello` lists revisions; old ReplicaSets are kept (scaled to zero) so `rollout undo` can switch back. `revisionHistoryLimit` (default 10) sets how many.

### Rolling update knobs
```yaml
spec:
  minReadySeconds: 5            # a new pod must stay Ready this long to count as available
  progressDeadlineSeconds: 600  # default; after this the rollout is marked as failed
  strategy:
    type: RollingUpdate         # default; the alternative, Recreate, kills all pods first
    rollingUpdate:
      maxSurge: 1               # extra pods allowed above replicas during the rollout
      maxUnavailable: 0         # pods allowed below replicas
```

Both default to `25%`. With 2 replicas, 25% rounds `maxSurge` up to 1 and `maxUnavailable` down to 0, so the defaults happen to be safe here. With 4 replicas, `maxUnavailable` becomes 1, so a quarter of capacity can be missing mid-rollout. `maxUnavailable: 0` keeps full capacity at the cost of needing room for a surge pod.

A failed rollout is not rolled back automatically. If the new pods never become Ready, the Deployment stops progressing, the old pods keep serving, and `kubectl rollout status` eventually reports that the deadline was exceeded. You run `rollout undo`, or fix and re-apply.

### The selector is immutable
`spec.selector` can't be changed after creation (in `apps/v1`). Adding a label to the selector of an existing Deployment fails with `field is immutable`; you'd have to delete and recreate it. Adding labels to the *template* only is fine.

**Drill:** add `strategy` with `maxSurge: 1` and `maxUnavailable: 0`, `minReadySeconds: 5` and `revisionHistoryLimit: 5`. Check offline: `q Deployment 0 spec.strategy.rollingUpdate` prints `{'maxSurge': 1, 'maxUnavailable': 0}`, and `./check.sh` passes. On kind: apply, then break the image with `kubectl set image deploy/hello web=nginxinc/nginx-unprivileged:does-not-exist`, watch `kubectl get pods -w` (the new pod sits in `ImagePullBackOff` while both old pods keep serving), and recover with `kubectl rollout undo deploy/hello`.

---

## 2. Services, labels and endpoints

### What a ClusterIP Service is
A Service gets a stable virtual IP and a DNS name. kube-proxy (or the CNI plugin) programs every node so traffic to that IP is spread over the **ready** pods matching the selector. There's no process listening on the virtual IP; it's routing rules.

DNS names inside the cluster:

| Name | Works from |
|---|---|
| `hello` | pods in the same namespace |
| `hello.default` | any namespace |
| `hello.default.svc.cluster.local` | anywhere in the cluster (the full name) |

### Endpoints and EndpointSlices
The control plane keeps a list of the pod IPs behind each Service, in **EndpointSlice** objects. `kubectl get endpoints hello` still works and is what the lesson uses, but the `v1` Endpoints API is deprecated since Kubernetes 1.33 and prints a warning there. The modern equivalent:

```bash
kubectl get endpointslices -l kubernetes.io/service-name=hello
```

Empty endpoints = the selector matches no pods, or none of them is Ready. That's the first thing to check when a Service "doesn't work".

### port, targetPort, containerPort
```
client ──► hello:80 (port) ──► pod IP:8080 (targetPort) == containerPort 8080
```

`targetPort` can name a container port (`targetPort: http`), as the solution does. Then the container can move to another port number without touching the Service. `containerPort` itself is informational: the app listens wherever it listens. A wrong `targetPort` gives you endpoints but `connection refused`.

### Service types
| Type | Reachable from | On kind |
|---|---|---|
| `ClusterIP` (default) | inside the cluster | `kubectl port-forward` to reach it from your laptop |
| `NodePort` | every node's IP on a port in 30000–32767 | works, but kind nodes are Docker containers, so you need `extraPortMappings` in the kind config |
| `LoadBalancer` | an external load balancer the cloud creates | stays `<pending>` unless you run something like `cloud-provider-kind` |
| headless (`clusterIP: None`) | DNS returns the pod IPs directly; no virtual IP | used by StatefulSets and client-side load balancing |

### Labels conventions
Kubernetes recommends a common set: `app.kubernetes.io/name`, `app.kubernetes.io/instance`, `app.kubernetes.io/version`, `app.kubernetes.io/part-of`, `app.kubernetes.io/managed-by`. Helm charts (lesson 008) use them. Keep selectors small and stable (name and instance), and put changing things like `version` only on the template.

**Drill:** add a second Service named `hello-headless` with `clusterIP: None`, the same selector, and port `8080` with `targetPort: http`. Check offline: `q Service 1 metadata.name` prints `hello-headless`, and `./check.sh` passes (it checks the first Service). On kind, compare DNS answers from a throwaway pod: `kubectl run dns --rm -it --image=busybox:1.36 --restart=Never -- nslookup hello` (one virtual IP) vs `... nslookup hello-headless` (both pod IPs).

---

## 3. Probes

### Mechanics and defaults
| Field | Default | Meaning |
|---|---|---|
| `initialDelaySeconds` | 0 | wait before the first check |
| `periodSeconds` | 10 | time between checks |
| `timeoutSeconds` | 1 | a check slower than this fails |
| `failureThreshold` | 3 | consecutive failures to act |
| `successThreshold` | 1 | consecutive successes to recover (must be 1 for liveness and startup) |

Probe types: `httpGet` (2xx and 3xx count as success), `tcpSocket` (port accepts connections), `exec` (command exits 0), and `grpc` (the standard gRPC health protocol).

Worst-case time to act = roughly `periodSeconds × failureThreshold`. With defaults, a hung container is restarted after about 30 seconds.

### The three probes are independent
- **Startup** runs first; liveness and readiness don't run until it succeeds. If it never succeeds within `failureThreshold × periodSeconds`, the container is restarted. Use it for slow starters instead of a big `initialDelaySeconds` on liveness, which would also delay detecting a *real* hang.
- **Readiness** runs for the container's whole life, not just at startup. A pod can go unready under load and come back.
- **Liveness** restarts the container. It doesn't wait for readiness.

### Design rules
- **Liveness checks only the process.** "Can I serve a trivial request?" Never the database, never another service: if a shared dependency blips, every pod fails liveness at once and restarts together.
- **Readiness can be stricter**, but be careful there too: if every pod reports unready because the database is down, the Service has zero endpoints and clients get connection errors instead of a clean 503 from your app.
- **Make liveness more lenient than readiness** (higher threshold or period), so a slow pod is first taken out of traffic and only restarted if it stays stuck.
- **Probes cost something.** They run on every pod, forever. Keep the handler cheap.

### Shutdown is the other half
On delete, the pod is removed from endpoints and its containers get `SIGTERM` at about the same time; after `terminationGracePeriodSeconds` (default 30) they get `SIGKILL`. Because endpoint removal takes a moment to reach every node, apps that exit instantly on `SIGTERM` can drop a few requests. Lesson 012 in the backend track covers graceful shutdown in depth.

**Drill:** add a `startupProbe` on `/` (port `http`, `periodSeconds: 2`, `failureThreshold: 30`, so up to 60 s to start) and run `./check.sh`; `q Deployment 0 spec.template.spec.containers.0.startupProbe.failureThreshold` prints `30`. On kind: temporarily change the readiness path to `/nope` and apply. The pods show `0/1 Running` and never restart, `kubectl describe pod` shows `Readiness probe failed: HTTP probe failed with statuscode: 404`, and `kubectl get endpointslices -l kubernetes.io/service-name=hello -o yaml` shows `ready: false` in each endpoint's `conditions`. Put it back.

---

## 4. Resources and QoS

### Units
- CPU: `1` = one core; `500m` = half a core; `50m` = 5% of a core.
- Memory: `Mi`/`Gi` are powers of two (`64Mi` = 64 × 2^20 bytes); `M`/`G` are powers of ten. Lowercase `m` means *milli*: `memory: 128m` means 0.128 bytes, a classic typo for `128Mi`.

### Requests vs limits, mechanically
| | CPU | Memory |
|---|---|---|
| request | scheduling: the node must have this much unreserved; also the container's share under contention | scheduling, and eviction ranking under node memory pressure |
| limit | a CFS quota: use more within a 100 ms period and the container is **throttled** until the next period | the cgroup limit: exceed it and the kernel **OOM-kills** a process; the container restarts with exit code 137 and reason `OOMKilled` |

If you set a limit without a request, the request defaults to the limit.

### QoS classes
Kubernetes derives a class per pod from its requests and limits:

| Class | Rule | Under node memory pressure |
|---|---|---|
| `Guaranteed` | every container has CPU and memory requests equal to limits | evicted last |
| `Burstable` | anything in between (the solution is Burstable) | evicted after BestEffort pods, roughly by how far they exceed their requests |
| `BestEffort` | no requests or limits at all | evicted first |

### The trade-offs
- **No CPU limit** (the solution's choice) lets a pod use idle CPU, and avoids throttling, which shows up as latency spikes even when average CPU looks low. The cost: a busy pod can slow neighbours down to their requests.
- **Memory limit = request** makes behaviour predictable: the scheduler reserves exactly what the pod may use. Setting memory requests far below real usage overcommits the node, and the node then evicts pods when memory runs out.
- **Right-size from data**, not guesses: watch real usage (`kubectl top pods` with metrics-server installed, or Prometheus in lesson 009), set requests near typical usage and memory limits with headroom for peaks.
- Language runtimes need to know their limit. Modern JVMs size the heap from the container's memory limit. Go 1.25+ sets `GOMAXPROCS` from the CPU limit, but its garbage collector only respects a memory limit you pass with `GOMEMLIMIT`. Node.js may need `--max-old-space-size`.

**Drill:** make the pod `Guaranteed` by setting CPU and memory limits equal to the requests (`cpu: 50m`, `memory: 64Mi` in both). Check offline: `q Deployment 0 spec.template.spec.containers.0.resources` shows identical `requests` and `limits`, and `./check.sh` passes. On kind: `kubectl get pods -l app=hello -o jsonpath='{.items[*].status.qosClass}'` prints `Guaranteed Guaranteed`. Write down what you gave up (CPU bursting), then decide which version you'd ship.

---

## 5. The kubectl workflow

### Declarative first
`kubectl apply -f` sends desired state; the server merges it with what's there. Keep manifests in git and apply them, rather than editing live objects with `kubectl edit` or `kubectl scale`, which drift away from what's in git. (Lesson 006 automates the apply; lesson 008 templatizes it.)

```bash
kubectl diff -f exercise/app.yaml           # what would change, before applying
kubectl apply -f exercise/app.yaml --dry-run=server   # full server-side validation, no changes
kubectl explain deployment.spec.strategy    # built-in field docs for your cluster's version
```

### A debugging order that works
| Step | Command | Looks for |
|---|---|---|
| 1. Overview | `kubectl get pods -l app=hello -o wide` | STATUS, READY, RESTARTS, node |
| 2. Why | `kubectl describe pod <pod>` | Events at the bottom: scheduling, image pulls, probe failures, OOM |
| 3. App output | `kubectl logs <pod>`; `--previous` for the crashed instance | stack traces |
| 4. Traffic path | `kubectl get svc,endpointslices` | selectors and ready addresses |
| 5. Inside | `kubectl exec -it <pod> -- sh`, or `kubectl debug` for images without a shell | DNS, env, files |
| 6. Cluster view | `kubectl get events --sort-by=.lastTimestamp` | everything recent in the namespace |

Common STATUS values: `Pending` (can't be scheduled: not enough CPU or memory requested anywhere, or a volume issue), `ImagePullBackOff` (wrong image or tag, or missing pull credentials), `CrashLoopBackOff` (the container keeps exiting; check `logs --previous`), `OOMKilled` (memory limit).

### Contexts
`kubectl` talks to whatever cluster the current context points at. kind names its context `kind-<cluster name>` (here `kind-lab`). Before anything destructive, check `kubectl config current-context`. Many people show it in their shell prompt for this reason.

### kind specifics
- Each kind "node" is a Docker container; images you build locally must be loaded with `kind load docker-image <image> --name lab` before pods can use them (or pushed to a registry).
- `kind delete cluster --name lab` removes everything; nothing persists, so it's safe to experiment.

**Drill:** add the label `app.kubernetes.io/part-of: tutorial` to the pod template only (not to any selector) and run `./check.sh`. On kind: `kubectl diff -f exercise/app.yaml` shows the change before you apply; apply it and see a new ReplicaSet appear (`kubectl get rs -l app=hello`), because the template changed. Then also add the label to `spec.selector.matchLabels` and apply again: read the `field is immutable` error. Revert that last change.

---

## Further reading
- [Kubernetes docs: Deployments](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/)
- [Kubernetes docs: Service](https://kubernetes.io/docs/concepts/services-networking/service/)
- [Kubernetes docs: EndpointSlices](https://kubernetes.io/docs/concepts/services-networking/endpoint-slices/)
- [Configure liveness, readiness and startup probes](https://kubernetes.io/docs/tasks/configure-pod-container/configure-liveness-readiness-startup-probes/)
- [Resource management for pods and containers](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/)
- [Pod quality of service classes](https://kubernetes.io/docs/concepts/workloads/pods/pod-qos/)
- [Recommended labels](https://kubernetes.io/docs/concepts/overview/working-with-objects/common-labels/)
- [kubectl quick reference](https://kubernetes.io/docs/reference/kubectl/quick-reference/)
- [kind documentation](https://kind.sigs.k8s.io/)

Back to [the lesson](README.md).
