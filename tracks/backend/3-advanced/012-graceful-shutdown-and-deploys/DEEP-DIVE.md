# 012 · Deep dive: Graceful shutdown and deploys

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/` you can check with `go test -race`.

Contents:
1. [Signals](#1-signals)
2. [`http.Server.Shutdown`](#2-httpservershutdown)
3. [Liveness vs readiness](#3-liveness-vs-readiness)
4. [The shutdown sequence](#4-the-shutdown-sequence)
5. [Rolling deploys and other strategies](#5-rolling-deploys-and-other-strategies)

---

## 1. Signals

### Which signals you'll see

| Signal | Sent by | Catchable? |
|---|---|---|
| `SIGTERM` | Kubernetes, `docker stop`, systemd, `kill <pid>` | yes: "please shut down" |
| `SIGINT` (`os.Interrupt`) | Ctrl-C in a terminal | yes |
| `SIGKILL` | the orchestrator after the grace period, the OOM killer, `kill -9` | **no**: the process just vanishes |
| `SIGHUP` | terminal closed; by convention "reload config" for daemons | yes |

Without any signal handling, a Go program that receives `SIGTERM` exits immediately: no deferred functions run, no buffers are flushed, in-flight requests are cut.

### `signal.NotifyContext` (Go 1.16+)
```go
ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
defer stop()
```
The returned context is cancelled when one of the signals arrives. `stop` unregisters the handler and restores the default behaviour. That gives a useful idiom: once shutdown has started, call `stop()` so a **second** Ctrl-C kills the process immediately instead of being swallowed:

```go
<-ctx.Done()
stop() // from now on, another Ctrl-C/SIGTERM uses the default action: exit now
log.Println("shutting down; press Ctrl-C again to force")
```

In the lesson's design `Run` blocks on `ctx.Done()` itself, so do this from a small goroutine in `main`: `go func() { <-ctx.Done(); stop() }()`. (Calling `stop` also cancels `ctx`, which is harmless here because it's already cancelled.)

`signal.Notify(ch, ...)` is the older, channel-based form. If you use it, give the channel a buffer of at least 1: the `signal` package doesn't block when sending, so a signal that arrives while nobody is receiving is dropped on an unbuffered channel.

### Gotchas
- **`log.Fatal` and `os.Exit` skip deferred calls.** `defer stop()`, `defer db.Close()` and `defer tp.Shutdown(ctx)` don't run. Do cleanup explicitly, or have `main` call a `run() error` function and exit only after it returns.
- **Containers: who is PID 1?** With a shell-form Dockerfile command (`CMD ./server`), PID 1 is `/bin/sh -c`, which typically doesn't forward `SIGTERM` to your program. Your app never hears it and gets `SIGKILL`ed at the end of the grace period. Use the exec form (`CMD ["/server"]` or `ENTRYPOINT ["/server"]`), or a tiny init like `tini`.
- **`docker stop` waits 10 s by default** before `SIGKILL`, not Kubernetes' 30 s. Check the grace period of every platform you deploy to.

**Drill:** prove `Run` works with a *real* signal. Create `exercise/signal_test.go` starting with `//go:build unix` (the `unix` constraint exists since Go 1.19). In a test, call `signal.NotifyContext(context.Background(), syscall.SIGTERM)`, start `Run` in a goroutine on a `127.0.0.1:0` listener with a no-op `Sleep` and a 1 s `Timeout`, then send yourself the signal with `syscall.Kill(syscall.Getpid(), syscall.SIGTERM)`. Use the test file's `wait` helper to assert `Run` returns `nil`. Because `NotifyContext` registered for `SIGTERM` first, the test process isn't killed. Don't mark this test `t.Parallel()`. Run `go test -race`.

---

## 2. `http.Server.Shutdown`

### What it does, step by step
1. Closes all listeners: new connection attempts are refused.
2. Closes idle keep-alive connections.
3. Waits for active connections to finish their current request and become idle, then closes them.
4. Returns `nil` when everything is closed, or the context's error if `ctx` expires first.

And at the very start, `Serve`/`ListenAndServe` return `http.ErrServerClosed` **immediately**. This is a classic bug:

```go
// WRONG: main returns as soon as Serve does, killing in-flight requests
go func() { <-ctx.Done(); srv.Shutdown(context.Background()) }()
if err := srv.ListenAndServe(); err != http.ErrServerClosed { log.Fatal(err) }
// main exits here, while Shutdown is still waiting for requests
```

The program must wait for `Shutdown` to *return*, not for `Serve`. `Run` in the exercise gets this right by calling `Shutdown` itself and only then reading `serveErr`.

### What it doesn't do
- **It doesn't cancel request contexts.** A handler blocked for minutes keeps `Shutdown` waiting until its context times out. If handlers should notice shutdown, give them a context you control via `srv.BaseContext` and cancel it when you give up waiting.
- **It doesn't track hijacked connections** (WebSockets, raw TCP after `Hijack`). Register a callback with `srv.RegisterOnShutdown(func() { ... })` to tell them to close. `Shutdown` starts each registered function in its own goroutine and doesn't wait for it to finish.
- **It doesn't force anything on timeout.** When `Shutdown` returns `context.DeadlineExceeded`, the stuck connections are *still open*. Call `srv.Close()` to close them hard (their request contexts are then cancelled because the connection is gone).
- **A server can't be restarted** after `Shutdown`; create a new `http.Server`.

For HTTP/2 connections, the server sends a `GOAWAY` frame during shutdown, which tells the client to open new streams elsewhere.

### Keep-alives during drain
Clients that hold keep-alive connections keep reusing them, even after your pod is removed from the load balancer's list, because the connection already exists. `srv.SetKeepAlivesEnabled(false)` at the start of the drain makes the server close each connection after its current response, so clients reconnect, through the load balancer, to a healthy instance. The `net/http` docs mention servers shutting down as a case for this.

### Timeouts that help shutdown
A server with no timeouts can be held open by slow or malicious clients. Set `ReadHeaderTimeout` (protects against slowloris), plus `ReadTimeout`/`WriteTimeout`/`IdleTimeout` sized to your endpoints. A request that can't take longer than `WriteTimeout` can't hold `Shutdown` longer than that either.

**Drill:** in `exercise/shutdown.go`, when `srv.Shutdown` returns an error, call `srv.Close()` before returning the wrapped error. Extend `TestRunShutdownTimeout`: keep the channel returned by `h.get("/slow")`, and after `Run` returns, assert with `wait` that this request finishes with a non-nil `err` (the connection was closed hard). Without your `Close`, the handler stays blocked and `wait` times out. Run `go test -race`.

---

## 3. Liveness vs readiness

### Kubernetes' three probes

| Probe | Failing means | Kubernetes action | Typical check |
|---|---|---|---|
| startup | still starting | hold off the other probes | same as liveness, with a generous `failureThreshold` |
| liveness | broken beyond repair | restart the container | "can this process still serve at all?" (cheap, in-process) |
| readiness | don't send traffic now | remove from Service endpoints | "warmed up, not draining, can reach what I need" |

Probe settings you'll tune: `periodSeconds` (default 10), `timeoutSeconds` (default 1), `failureThreshold` (default 3). With the defaults, a pod that starts failing readiness keeps receiving traffic for up to ~30 s. Probes are slow signals; don't rely on them for the shutdown path (section 4).

### Liveness pitfalls
- **Dependencies in liveness** turn a shared outage (database failover) into a fleet-wide restart loop, as the lesson's Check-yourself shows.
- **Expensive checks** with a 1 s timeout fail under CPU throttling or GC pauses, and Kubernetes restarts a busy but healthy pod, making the overload worse.
- **Liveness that never fails** is useless but harmless. A liveness probe that is too eager is harmful. When unsure, keep it trivial, as `/healthz` is in the exercise.

### Readiness and shared dependencies
Should readiness fail when the database is down? It's a real tradeoff:
- **Yes**: traffic shifts to instances that *can* reach it (useful when the failure is local to some pods, like a bad connection pool).
- **No**: if every pod depends on the same database, all of them go unready, the Service has zero endpoints, and clients get connection errors instead of a fast, informative `503` from your app.

A common middle ground: readiness covers *local* state (warm-up done, not draining, own resources OK), and handlers return `503` with `Retry-After` for shared-dependency failures.

### Implementation notes
- Probe handlers must be cheap and must not take locks shared with slow paths. That's why the lesson uses `atomic.Bool` for the ready flag.
- Serve probes on the same server as traffic (so they reflect its real health), but keep them out of auth middleware and request logs, or they flood your logs every few seconds.

**Drill:** add an optional dependency check to `Health` in `exercise/shutdown.go`: a field `Check func(context.Context) error`. `/readyz` returns 503 if not ready *or* if `Check` is set and returns an error (call it with `context.WithTimeout(r.Context(), time.Second)`). `/healthz` must not call it. In a test, set `Check` to return an error and assert `/readyz` is 503 and `/healthz` is still 200 while `SetReady(true)`. `TestHealthProbes` must still pass. Run `go test -race`.

---

## 4. The shutdown sequence

### What Kubernetes does when a pod is deleted
1. The pod is marked *Terminating*. **At the same time**, two things start independently:
   - the kubelet runs the container's `preStop` hook (if any), then sends `SIGTERM`;
   - the control plane removes the pod from the Service's EndpointSlices, and every kube-proxy, ingress controller and load balancer picks that up *on its own schedule*.
2. When `terminationGracePeriodSeconds` (default 30 s) has passed since step 1, everything still running gets `SIGKILL`. The `preStop` hook's time counts against the same budget.

Because the two branches race, your process can receive `SIGTERM` *before* the load balancers stop routing to it. That's why the drain delay exists: keep serving normally for a few seconds after `SIGTERM`. Flipping readiness to 503 is belt and braces: Kubernetes already removes terminating pods from endpoints, but load balancers that health-check pods directly need the 503.

### Drain delay: in the app or in `preStop`?

| | In the app (`DrainDelay`) | `preStop` sleep |
|---|---|---|
| Works outside Kubernetes | yes | no |
| Needs a `sleep` binary in the image | no | yes (`exec: command: ["sleep", "5"]`), which a distroless or `scratch` image doesn't have |
| App code | slightly more | none |

Newer Kubernetes versions also offer a built-in `sleep` action for `preStop` that needs no binary; check your cluster's version. Do one or the other: a `preStop` sleep plus an in-app `DrainDelay` add up against the grace period.

### Budgeting the grace period
```
terminationGracePeriodSeconds  >  preStop + DrainDelay + Shutdown timeout + cleanup + margin
            30 s               >     0    +     5 s    +       20 s       +   2 s   + 3 s
```
"Cleanup" is everything after the HTTP server stops: stopping queue consumers, flushing telemetry (lesson 011's tracer provider `Shutdown`), closing the database pool. Shut down in reverse order of dependency: stop taking work first, close the things that work needs last.

### Remaining races
Even with all this, a request can hit a closing connection at exactly the wrong moment. The last line of defence is on the client side: retry idempotent requests on connection errors (lesson 009).

**Drill:** add `func (c ShutdownConfig) Fits(grace time.Duration) error` to `exercise/shutdown.go`. It returns an error naming the numbers when `DrainDelay + Timeout` is not at least 2 s below `grace`. Table-test it with the lesson's examples: 5 s + 20 s with a 30 s grace is fine, 5 s + 60 s with 30 s is not, and 5 s + 24 s with 30 s fails the margin. Then, in `Run`, call `srv.SetKeepAlivesEnabled(false)` right after marking the server not ready. Run `go test -race`.

---

## 5. Rolling deploys and other strategies

### Rolling update mechanics (Kubernetes Deployment)
- `maxSurge` (default 25%): how many extra pods may exist above the desired count during the rollout.
- `maxUnavailable` (default 25%): how many may be missing. `maxUnavailable: 0` with `maxSurge: 1` means "never drop below full capacity", at the cost of a slower rollout.
- A new pod counts as available only once it's **ready** (and has stayed ready for `minReadySeconds`, default 0). So an honest readiness probe is what makes a rollout safe: a pod that says ready before its caches are warm takes full traffic cold.
- `progressDeadlineSeconds` marks a rollout as failed if it doesn't progress; `kubectl rollout undo` goes back.

Node drains and cluster upgrades evict pods too. A **PodDisruptionBudget** limits how many pods of an app can be voluntarily evicted at once.

### Strategies compared

| Strategy | How | Rollback | Cost | Risk exposure |
|---|---|---|---|---|
| Rolling | replace instances a few at a time | another rollout (minutes) | ~no extra capacity | every user gradually, versions mixed during rollout |
| Blue-green | run a full new environment, switch the router at once | switch back (seconds) | double capacity during the switch | all users at the moment of switching |
| Canary | send a small share (1%, 5%, ...) to the new version, watch error rate and latency, then increase | route the share back | small | only the canary share |

Canaries are only as good as what you watch: compare the canary's error rate and p99 against the stable version, ideally automatically. Feature flags go one step further: they separate *deploying* code from *releasing* a feature, so a bad feature can be switched off without any deploy.

### Mixed versions are the normal state
During any rollout (and for the whole life of a canary), old and new versions serve traffic side by side, read the same database, and consume the same queues. So:
- **Database changes are expand-then-contract**: add the new column (both versions work), deploy code that writes both and reads new, backfill, deploy code that stops using the old column, then drop it. Never rename or drop in one step.
- **APIs and message formats** must accept both old and new shapes for at least one release.
- **Long-lived connections don't rebalance.** gRPC (HTTP/2) and WebSocket clients stay attached to old instances. Graceful shutdown (GOAWAY, closing WebSockets via `RegisterOnShutdown`) and a server-side maximum connection age keep load spreading to new pods.

**Drill:** make readiness honest at startup. Add `Warmup func(context.Context) error` to `ShutdownConfig` in `exercise/shutdown.go`. In `Run`, start serving first (so liveness answers), then call `Warmup` if it's set, and only then `SetReady(true)`. If `Warmup` fails, shut the server down and return the error. Test it: a `Warmup` that blocks on a channel; while it's blocked, assert `health.Ready()` is false; close the channel and assert it becomes true (poll with a short loop, since it happens in `Run`'s goroutine). The existing tests leave `Warmup` nil and must still pass. Run `go test -race`.

---

## Further reading
- [`http.Server.Shutdown`](https://pkg.go.dev/net/http#Server.Shutdown)
- [`signal.NotifyContext`](https://pkg.go.dev/os/signal#NotifyContext)
- [Kubernetes: pod termination](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/#pod-termination)
- [Kubernetes: liveness, readiness and startup probes](https://kubernetes.io/docs/concepts/configuration/liveness-readiness-startup-probes/)
- [Kubernetes: container lifecycle hooks](https://kubernetes.io/docs/concepts/containers/container-lifecycle-hooks/)
- [Kubernetes: Deployments (rolling update strategy)](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/)
- [Kubernetes: disruptions and PodDisruptionBudgets](https://kubernetes.io/docs/concepts/workloads/pods/disruptions/)

Back to [the lesson](README.md).
