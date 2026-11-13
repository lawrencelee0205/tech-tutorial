# 005 · Kubernetes basics on kind

> Track: `infra` · Level: intermediate · Time: ~30 min

## Why it matters (2 min)
Kubernetes runs your container N times, restarts it when it dies, and routes traffic only to healthy copies, *if* you tell it what "healthy" means and how much CPU and memory it needs. An AI can write a Deployment in seconds. Choosing the probes, resources and replica count is a reliability decision, and getting it wrong causes outages: a pod that never receives traffic, restart loops, OOM kills.

## Core concepts (8–10 min)

```
Service "hello" (stable name + virtual IP: http://hello)
   │  selects pods by label  app=hello  (only Ready pods get traffic)
   ▼
Deployment "hello" ──► ReplicaSet ──► Pod ┐  app=hello
   (desired state:                    Pod ┘  app=hello
    2 replicas of this template)
```

| Object | Job |
|---|---|
| **Pod** | one or more containers scheduled together; disposable, gets a new IP each time |
| **Deployment** | keeps N pods of a template running; rolls out new versions gradually |
| **Service** | stable DNS name + load balancing to pods whose **labels match its selector** |

**Labels are the glue.** `Deployment.spec.selector` must match the pod template's labels, and so must `Service.spec.selector`. A typo here = a Service with **zero endpoints**: no error, just `connection refused`. Check with `kubectl get endpoints hello`.

**Probes:**

| Probe | When it fails | Use for |
|---|---|---|
| `readinessProbe` | pod is removed from Service endpoints (no traffic) | "not ready yet" / "temporarily overloaded" |
| `livenessProbe` | container is **restarted** | "hung, only a restart helps". Keep it cheap and lenient |
| `startupProbe` | holds off the other probes until it passes | slow-starting apps |

Don't point liveness at an endpoint that checks the database: a DB blip would then restart *every* pod at once.

**Resources:**
- `requests`: what the scheduler reserves. Pods are placed on nodes by requests, and the HPA (lesson 010) computes utilisation against them.
- `limits.memory`: going over it gets the container **OOMKilled**.
- `limits.cpu`: going over it gets the container *throttled*, not killed. Many teams set no CPU limit to avoid throttling-induced latency.

**Commands:**

```bash
kind create cluster --name lab                 # Kubernetes in Docker, ~1 min
kubectl apply -f app.yaml                      # declarative: desired state
kubectl get pods -l app=hello -w               # watch them become Ready (1/1)
kubectl describe pod <name>                    # Events at the bottom: why it's not running
kubectl get endpoints hello                    # which pod IPs the Service routes to
kubectl port-forward svc/hello 8080:80         # then: curl localhost:8080
kubectl rollout status deploy/hello / kubectl rollout undo deploy/hello
kind delete cluster --name lab
```

## Hands-on (10–15 min)
`exercise/app.yaml` has a working skeleton with several reliability bugs and TODOs: one replica, `:latest`, no probes, no resources, and a Service that selects nothing on the wrong port. Fix it.

```bash
cd tracks/infra/2-intermediate/005-kubernetes-basics-on-kind
./check.sh                      # structural checks (no cluster needed)
```

Then, if you have Docker running, do it for real (install: [kind](https://kind.sigs.k8s.io/docs/user/quick-start/#installation), [kubectl](https://kubernetes.io/docs/tasks/tools/)):

```bash
kind create cluster --name lab
kubectl apply -f exercise/app.yaml
kubectl get pods,endpoints -l app=hello
kubectl port-forward svc/hello 8080:80 &  curl -s localhost:8080 | head -3
kubectl delete pod -l app=hello --wait=false && kubectl get pods -w   # self-healing
kind delete cluster --name lab
```

Done = `PASS`. With `kubectl` and a running cluster, `check.sh` also does a server-side dry run; otherwise it prints `SKIP` for that part.

## Check yourself
1. `kubectl get pods` shows all pods `Running` and `1/1`, but `curl http://hello` from another pod times out. What do you check first?
2. A pod shows `0/1 Running` and never becomes ready, but never restarts either. Which probe is failing?
3. Your liveness probe calls `/health`, which queries Postgres. Postgres fails over for 40 seconds. What happens?

<details>
<summary>Answers</summary>

1. `kubectl get endpoints hello`. If it's empty, the Service selector doesn't match the pod labels. If it has IPs, check that `targetPort` matches the container port.
2. The readiness probe: it keeps the pod out of the Service but doesn't restart it. `kubectl describe pod` shows the probe failures in Events.
3. Every pod fails liveness at once and gets restarted. A database blip becomes a full outage plus a restart storm. Liveness should check only the process itself; put dependency checks (if any) in readiness.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (Deployments and rollouts, Services and labels, probes, resources and QoS, kubectl workflow), each with a drill
- [Kubernetes concepts: Workloads](https://kubernetes.io/docs/concepts/workloads/)
- [Configure liveness, readiness and startup probes](https://kubernetes.io/docs/tasks/configure-pod-container/configure-liveness-readiness-startup-probes/)
- [kind quick start](https://kind.sigs.k8s.io/docs/user/quick-start/)

## Next
→ [006 · CI/CD with GitHub Actions](../006-ci-cd-with-github-actions/)
