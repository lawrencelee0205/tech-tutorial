# 012 · Graceful shutdown and deploys

> Track: `backend` · Level: advanced · Time: ~30 min

## Why it matters (2 min)
Every deploy, autoscale-in and node drain kills your processes. If a process just dies, every in-flight request fails: a deploy becomes a small outage, several times a day. A graceful shutdown makes deploys invisible to users. Getting it right means coordinating your code with the orchestrator and the load balancer (signals, probes, timeouts), and the right numbers depend on your traffic, which is why this stays a human decision.

## Core concepts (8–10 min)

**Signals.** Orchestrators send `SIGTERM`, wait a grace period (Kubernetes: `terminationGracePeriodSeconds`, default 30 s), then `SIGKILL`, which can't be caught. Turn the signal into a context:

```go
func main() {
    ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
    defer stop()
    ln, err := net.Listen("tcp", ":8080")
    if err != nil { log.Fatal(err) }
    cfg := ShutdownConfig{DrainDelay: 5 * time.Second, Timeout: 20 * time.Second, Sleep: sleepCtx} // SleepCtx from lesson 009
    if err := Run(ctx, &http.Server{Handler: mux}, ln, health, cfg); err != nil {
        log.Fatal(err)
    }
}
```

**`http.Server.Shutdown(ctx)`** closes the listeners, closes idle connections, and waits for active requests to finish (or for `ctx` to expire). `ListenAndServe`/`Serve` then return `http.ErrServerClosed`, which is the expected result, not a failure. Long-lived connections (WebSockets, hijacked conns) aren't tracked: use `srv.RegisterOnShutdown` to tell them to close.

**Liveness vs readiness:**

| Probe | Question | On failure | Must NOT depend on |
|---|---|---|---|
| Liveness `/healthz` | Is the process stuck beyond repair? | container restarted | the database or other dependencies (a DB blip would restart your whole fleet) |
| Readiness `/readyz` | Should I get traffic *right now*? | removed from the load balancer | |

**The shutdown sequence:**

```
SIGTERM ─► readiness = 503 ─► keep serving for DrainDelay ─► Shutdown(timeout) ─► exit
           (LB stops sending      (LB/endpoints catch up;       (no new conns;
            new requests)          requests still arrive)         in-flight finish)
```

Why the drain delay? Removing a pod from load balancers is *eventually consistent*: for a few seconds after SIGTERM, traffic still arrives. Stop accepting immediately and those requests get connection errors. Budget: `DrainDelay + Timeout < terminationGracePeriodSeconds`.

**Rolling deploys** replace instances a few at a time (`maxUnavailable`, `maxSurge`), waiting for each new one to be *ready* before killing an old one. That only works if readiness is honest (warm caches, DB connected) and shutdown is graceful. Also make releases backward compatible: during a rollout, old and new versions serve side by side, so DB schema changes must be expand-then-contract.

## Hands-on (10–15 min)
Implement `Health` (liveness and readiness) and `Run` (serve, then drain and shut down gracefully on context cancellation) in `exercise/shutdown.go`. The tests run a real server on a loopback port, keep a request in flight while "SIGTERM" arrives, and check it still completes.

```bash
cd tracks/backend
go test -race ./3-advanced/012-graceful-shutdown-and-deploys/exercise/
```

Done = `ok`. Stuck for 10+ minutes? Look at `solution/`. Bonus: write the `main` above, run it, start `curl localhost:8080/slow` against a slow handler, and press Ctrl-C.

## Check yourself
1. Your liveness probe pings the database. The database has a 30-second failover. What happens?
2. Why derive the `Shutdown` context from `context.Background()` instead of the signal context?
3. Grace period 30 s, drain delay 5 s, shutdown timeout 60 s. What goes wrong?

<details>
<summary>Answers</summary>

1. Every instance fails liveness at once and Kubernetes restarts them all, turning a 30 s database blip into a full outage with cold starts on top. Dependency checks belong in readiness (and even there, carefully), never in liveness.
2. The signal context is already cancelled when shutdown starts, so `Shutdown` would return immediately with `context.Canceled` and drop every in-flight request: the opposite of graceful.
3. After 30 s the orchestrator sends SIGKILL, so the last 35 s of the "graceful" window never happen and long requests are cut off anyway. Keep `DrainDelay + Timeout` safely under the grace period (e.g. 5 s + 20 s < 30 s), or raise the grace period.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (signals, `http.Server.Shutdown`, liveness vs readiness, the shutdown sequence, rolling deploys), each with a drill
- [`http.Server.Shutdown`](https://pkg.go.dev/net/http#Server.Shutdown)
- [Kubernetes: pod termination](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/#pod-termination)
- [Kubernetes: liveness, readiness and startup probes](https://kubernetes.io/docs/concepts/configuration/liveness-readiness-startup-probes/)

## Next
→ That's the end of the backend track. Revisit the lessons whose "Check yourself" questions still feel shaky, then build something end to end: a small service that uses every lesson (JSON API, middleware, structured logs with trace IDs, retries with a circuit breaker, profiling, graceful shutdown).
