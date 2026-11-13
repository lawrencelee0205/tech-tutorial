# 006 · Context and cancellation

> Track: `backend` · Level: intermediate · Time: ~25 min

## Why it matters (2 min)
When a client disconnects or a deadline passes, every goroutine, query and downstream call working for that request should stop. If they don't, a slow dependency turns into a pile-up of zombie work that eats memory and connections until the service falls over. `context.Context` is how Go carries "stop now" across function and service boundaries; deciding *where* deadlines are set and who cancels what is design, not syntax.

## Core concepts (8–10 min)

**What a context carries:** a cancellation signal (`ctx.Done()` channel), an optional deadline, the reason (`ctx.Err()` is `context.Canceled` or `context.DeadlineExceeded`), and request-scoped values.

**Contexts form a tree.** Derived contexts are cancelled when their parent is:

```go
ctx, cancel := context.WithTimeout(r.Context(), 2*time.Second)
defer cancel()                 // always: releases timers even on success (go vet checks this)
rows, err := db.QueryContext(ctx, q)
```

```
r.Context()  (cancelled if the client disconnects)
 └── WithTimeout 2s          (this handler's budget)
      ├── db.QueryContext     ← stops when either fires
      └── WithCancel          (cancel siblings on first error)
           ├── call A
           └── call B
```

**Deadlines only shrink.** `WithTimeout(parent, 1*time.Hour)` on a parent with 50 ms left still expires in 50 ms. So a deadline set at the edge propagates through every layer for free; in gRPC it even crosses the network (lesson 008).

**Conventions:** `ctx` is the first parameter; never store it in a struct; never pass `nil` (use `context.TODO()`); check `ctx.Err()` in long loops.

**Goroutine leaks** come from goroutines blocked forever on a channel nobody will touch again:

```go
ch := make(chan result)              // unbuffered
go func() { ch <- slowCall() }()     // if the caller returns early (timeout),
select { case r := <-ch: ...         // this send blocks forever: leaked goroutine
case <-ctx.Done(): return ctx.Err() }
```

Fixes: buffer the channel (`make(chan result, 1)`) so the send always completes, and pass `ctx` into `slowCall` so it stops too. Detect leaks in tests with [`go.uber.org/goleak`](https://github.com/uber-go/goleak) or in production via the goroutine count metric.

**Cancel on first error.** If one of N parallel calls fails and the whole request is going to fail anyway, cancel the others: you free resources and stop loading dependencies that are probably already struggling.

## Hands-on (10–15 min)
Implement `Recv`, `FetchAll` (cancel on first error, no leaks) and `FirstSuccess` (hedged request: first success wins, losers cancelled) in `exercise/ctx.go`.

```bash
cd tracks/backend
go test -race ./2-intermediate/006-context-and-cancellation/exercise/
```

Done = `ok`. Stuck for 10+ minutes? Look at `solution/`.

## Check yourself
1. A handler sets `context.WithTimeout(r.Context(), 5*time.Second)` and the load balancer in front times out after 3 s. What's wrong?
2. In `FirstSuccess`, what goes wrong if `results` is unbuffered?
3. Why must `FetchAll` wait for all goroutines even after it already has the first error?

<details>
<summary>Answers</summary>

1. After 3 s the client has gone, but your service keeps working for 2 more seconds on a response nobody will read. Inner timeouts should be *shorter* than outer ones (e.g. 2.5 s), so you fail fast and log it yourself. `r.Context()` is also cancelled when the client disconnects, which helps if the LB closes the connection.
2. After the winner is returned, nobody reads `results` any more, so each loser blocks forever on its send: one leaked goroutine per losing call, per request.
3. Otherwise goroutines outlive the call: they may still write to `results`, hold connections, or log after the request has finished, and under load these pile up. Returning only after `wg.Wait()` makes the function's concurrency invisible to the caller.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (what a context carries, the context tree, deadlines, conventions and values, goroutine leaks, cancel on first error), each with a drill
- [Go blog: Go concurrency patterns: context](https://go.dev/blog/context)
- [`context` package docs](https://pkg.go.dev/context)

## Next
→ [007 · Middleware](../007-middleware/)
