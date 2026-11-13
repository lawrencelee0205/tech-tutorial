# 006 · Deep dive: Context and cancellation

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/` you can check with `go test -race`.

Contents:
1. [What a context carries](#1-what-a-context-carries)
2. [The context tree](#2-the-context-tree)
3. [Deadlines and timeout budgets](#3-deadlines-and-timeout-budgets)
4. [Conventions and context values](#4-conventions-and-context-values)
5. [Goroutine leaks](#5-goroutine-leaks)
6. [Cancel on first error](#6-cancel-on-first-error)

---

## 1. What a context carries

### The interface
```go
type Context interface {
	Deadline() (deadline time.Time, ok bool)
	Done() <-chan struct{}
	Err() error
	Value(key any) any
}
```

| Method | Returns |
|---|---|
| `Done()` | a channel that is **closed** when the context is cancelled or its deadline passes. Can be `nil` for contexts that can never be cancelled (`context.Background()`); a `nil` channel in a `select` simply never fires. |
| `Err()` | `nil` while `Done` is open; afterwards `context.Canceled` or `context.DeadlineExceeded`, and it never changes again |
| `Deadline()` | the time the context will expire, and `ok == false` if there is none |
| `Value(key)` | a request-scoped value, or `nil` (section 4) |

A context is read-only. Code that receives one can *observe* cancellation, never trigger it. Only the code that created the context holds the `cancel` function.

### Two ways to notice cancellation
```go
// Blocking: wait for a result OR cancellation (this is Recv).
select {
case v := <-ch:
	return v, nil
case <-ctx.Done():
	return zero, ctx.Err()
}

// Polling: in a CPU-bound loop, check between chunks of work.
for _, row := range rows {
	if err := ctx.Err(); err != nil {
		return err
	}
	process(row)
}
```

Return `ctx.Err()` (or wrap it), not a new error, so callers can test it with `errors.Is(err, context.DeadlineExceeded)`. Libraries usually wrap the context error inside their own, so compare with `errors.Is`, never `==`.

### Why was it cancelled? `context.Cause` (Go 1.20+)
`ctx.Err()` only says "cancelled" or "deadline". Since Go 1.20 you can attach a reason:

```go
ctx, cancel := context.WithCancelCause(parent)
defer cancel(nil) // a nil cause means context.Canceled

// On the first failure, explain why everyone else is being stopped:
cancel(fmt.Errorf("fetch %s: %w", id, err))

// Anywhere that holds ctx (or a context derived from it):
fmt.Println(ctx.Err())          // context canceled (unchanged, so old code keeps working)
fmt.Println(context.Cause(ctx)) // fetch <id>: <err>, the error passed to cancel
```

`context.Cause` on a context cancelled without a cause returns the same as `ctx.Err()`. Go 1.21 added `WithDeadlineCause` and `WithTimeoutCause` for the deadline case. Causes make logs from cancelled siblings far more useful: "cancelled because fetch bad: boom" instead of a bare "context canceled".

**Drill:** switch `FetchAll` in `exercise/ctx.go` to `context.WithCancelCause` and pass the wrapped first error to `cancel`. Add a test like `TestFetchAllCancelsOnFirstError` whose slow fetch records `context.Cause(ctx)` instead of `ctx.Err()`, and assert `errors.Is(cause, errBoom)`. The existing tests must still pass, because `ctx.Err()` is still `context.Canceled`.

---

## 2. The context tree

### Deriving contexts

| Constructor | Go | Child is done when... |
|---|---|---|
| `context.Background()` / `context.TODO()` | 1.7 | never (roots) |
| `WithCancel(parent)` | 1.7 | `cancel()` is called or parent is done |
| `WithTimeout(parent, d)` / `WithDeadline(parent, t)` | 1.7 | the deadline passes, `cancel()`, or parent is done |
| `WithValue(parent, k, v)` | 1.7 | parent is done (adds a value only) |
| `WithCancelCause(parent)` | 1.20 | like `WithCancel`, with a reason |
| `WithTimeoutCause` / `WithDeadlineCause` | 1.21 | like `WithTimeout`, with a reason |
| `WithoutCancel(parent)` | 1.21 | never: keeps the parent's values, drops its cancellation and deadline |

Cancellation flows **down** only. Cancelling a child never affects its parent or siblings; cancelling a parent cancels every descendant.

### Always call `cancel`
A cancellable child registers itself with its parent so it can be cancelled with it, and `WithTimeout` also starts a timer. Calling `cancel` (even after success) unregisters it and stops the timer. Skipping it leaks those resources until the parent ends, which for a long-lived parent is never. `go vet`'s `lostcancel` check catches the obvious cases. `cancel` is safe to call more than once and from several goroutines, so `defer cancel()` plus an early `cancel()` on error is fine.

### `WithoutCancel`: work that must outlive the request
After the handler returns, `r.Context()` is cancelled. For work that must finish anyway (an audit record, a cache write), detach it but keep the values (request ID, trace):

```go
ctx := context.WithoutCancel(r.Context())
ctx, cancel := context.WithTimeout(ctx, 5*time.Second) // detached is not unbounded
go func() {
	defer cancel()
	_ = audit.Write(ctx, event)
}()
```

### `AfterFunc`: bridging APIs that don't take a context (Go 1.21+)
`context.AfterFunc(ctx, f)` runs `f` in its own goroutine once `ctx` is done, and returns a `stop` function that unregisters it. It's handy for unblocking calls that only understand deadlines:

```go
stop := context.AfterFunc(ctx, func() {
	_ = conn.SetDeadline(time.Now()) // makes a blocked conn.Read return
})
defer stop()
n, err := conn.Read(buf)
```

**Drill:** add two tests for `FetchAll`. (1) After it returns an error, the *parent* context you passed in still has `Err() == nil`: the internal `cancel` only affected the child. (2) Start `FetchAll` with a parent from `context.WithCancel`, using a fetch that blocks on `<-ctx.Done()`; cancel the parent from another goroutine after 10 ms and assert `FetchAll` returns an error matching `context.Canceled`.

---

## 3. Deadlines and timeout budgets

### Deadlines only shrink
A child's deadline is the earlier of its own and its parent's. So the edge of your system sets one overall budget, and everything below inherits it without extra code:

```go
dl, ok := ctx.Deadline()
if ok && time.Until(dl) < 50*time.Millisecond {
	return errNotEnoughTime // fail fast: this call can't finish in time anyway
}
```

### Layered timeouts
Each layer's timeout should be a bit shorter than the layer outside it, so the inner one fires first and *you* log a meaningful error instead of the client seeing a dropped connection.

| Layer | Typical setting | Protects against |
|---|---|---|
| Load balancer / client | e.g. 30 s | the whole request |
| `http.Server` | `ReadHeaderTimeout`, `ReadTimeout`, `WriteTimeout`, `IdleTimeout` | slow or idle connections (slowloris) |
| Handler | `context.WithTimeout(r.Context(), ...)` or middleware (lesson 007) | one endpoint's total budget |
| Per call | `context.WithTimeout(ctx, ...)` around one DB or HTTP call | one slow dependency eating the whole budget |
| HTTP client | `http.Client{Timeout: ...}` | a call made without a deadline |

### Retries spend the same budget
Three retries with a 2 s per-attempt timeout under a 3 s request deadline is really "one attempt and a half". Give each attempt its own shorter child context, and stop retrying when `ctx.Err() != nil`.

### Cancellable waits
`time.Sleep` ignores context. For backoff between retries, wait on a timer and `ctx.Done()` together:

```go
func sleepCtx(ctx context.Context, d time.Duration) error {
	t := time.NewTimer(d)
	defer t.Stop()
	select {
	case <-t.C:
		return nil
	case <-ctx.Done():
		return ctx.Err()
	}
}
```

Since Go 1.23 (in modules declaring `go 1.23` or later, like this one) an unreferenced, unstopped timer can be garbage collected, so `time.After` in a loop no longer leaks timers. Explicit `Stop` is still the clearest code.

### Across the network
A deadline lives inside one process. To propagate it, send the remaining budget to the next service: gRPC does this for you (lesson 008); for plain HTTP you'd pass a header and rebuild the deadline on the other side.

**Drill:** add a test that calls `FetchAll` with a parent from `context.WithTimeout(context.Background(), 200*time.Millisecond)`. In the fetch, read `ctx.Deadline()`, then derive `inner, cancel := context.WithTimeout(ctx, time.Hour)` and read `inner.Deadline()` too. Record both (with a mutex) and assert that both are `ok` and both equal the parent's deadline (compare with `dl.Equal(parentDeadline)`, not `==`): `WithCancel` inside `FetchAll` inherited it, and the hour-long timeout could not extend it.

---

## 4. Conventions and context values

### The conventions, with reasons

| Convention | Why |
|---|---|
| `ctx context.Context` is the first parameter | consistent, easy to spot when it's missing |
| Don't store a context in a struct | a struct outlives a call; a context belongs to one call. Pass it to each method instead |
| Never pass `nil`; use `context.TODO()` if unsure | many functions call `ctx.Done()` and would panic |
| `Background()` only at the top: `main`, tests, startup | anywhere else it silently cuts off cancellation |
| Pass the derived `ctx`, not the parent | after `ctx, cancel := context.WithCancel(ctx)`, shadowing the name is deliberate |

`http.Request` stores a context (`r.Context()`), but that's a historical exception for compatibility, not a pattern to copy.

### Values: request-scoped metadata only
`context.WithValue` is for data that *describes the request* and crosses API boundaries, not for function parameters.

| Good fit | Bad fit |
|---|---|
| request ID, trace/span IDs | database handles, config |
| authenticated user/tenant (read-only) | optional parameters ("pass `limit` through ctx") |
| deadline-adjacent metadata (priority) | anything the function can't work without |

If a function needs it to work, make it a parameter: hidden dependencies in context make code hard to test and impossible to read.

### Keys: unexported types
```go
type requestIDKey struct{}

func WithRequestID(ctx context.Context, id string) context.Context {
	return context.WithValue(ctx, requestIDKey{}, id)
}

func RequestIDFrom(ctx context.Context) string {
	id, _ := ctx.Value(requestIDKey{}).(string) // comma-ok: "" if absent
	return id
}
```

- An unexported key type means no other package can read or overwrite your value by accident. A `string` key like `"user"` can collide with anyone else's `"user"`.
- `WithValue` panics on a `nil` or non-comparable key.
- Export accessor functions, not the key.
- `Value` walks up the chain one parent at a time, so lookups get slower as the chain grows. Fine for a handful of values; not a general-purpose map.
- Store immutable values. If two goroutines read a context value that someone mutates, that's a race like any other.

**Drill:** add `WithRequestID` and `RequestIDFrom` (as above) to `exercise/ctx.go`. Write a test that calls `FetchAll` with `WithRequestID(context.Background(), "req-1")` and a fetch that returns `RequestIDFrom(ctx)` as its result, and assert every result is `"req-1"`. Values survive `WithCancel`: derived contexts see their ancestors' values.

---

## 5. Goroutine leaks

### Common causes

| Leak | Why it blocks forever | Fix |
|---|---|---|
| Send on an unbuffered channel nobody reads | receiver returned early (timeout, first result won) | buffer it so every sender can finish, or `select` on `ctx.Done()` when sending |
| Receive on a channel nobody closes | producer forgot to `close`, or exited on error without closing | `defer close(out)` in the producer |
| Worker waiting on `jobs` forever | the pool's input was never closed | close the input, or select on a done channel |
| `ticker := time.NewTicker(...)` in a goroutine that never exits | no exit path | `defer ticker.Stop()` and a `case <-ctx.Done(): return` |
| Call without a deadline to a hung dependency | network read waits forever | context with a timeout, client timeouts |

### The two cures
1. **Make every send able to complete.** A results channel buffered to the number of senders (as `FirstSuccess` needs) guarantees nobody blocks, even if the reader is gone.
2. **Make every blocking operation also wait on `ctx.Done()`.** For producers:

```go
for _, v := range values {
	select {
	case out <- v:
	case <-ctx.Done():
		return ctx.Err()
	}
}
```

Both together is best: the buffer stops the goroutine from blocking on the send, and the context stops the *work* (the slow call) early.

### Finding leaks
- **Metrics:** export `runtime.NumGoroutine()`. A count that rises with traffic and never falls is a leak.
- **Goroutine profile:** `import _ "net/http/pprof"` registers `/debug/pprof/goroutine`. With `?debug=1` it groups goroutines by identical stack, so "4,000 goroutines blocked on line 52" points straight at the bug. Never expose this on a public port.
- **Tests:** compare `runtime.NumGoroutine()` before and after (polling briefly, since exiting takes a moment), or use `go.uber.org/goleak`.

**Drill:** add a `TestFirstSuccessNoLeak` that records `runtime.NumGoroutine()`, calls `FirstSuccess` 50 times with one fast call and two calls that return after `<-ctx.Done()`, then polls for up to a second until the count is back to the starting value (fail otherwise). It should pass. Now change the `results` channel in your `FirstSuccess` to unbuffered and run it again: it fails, because each losing call is stuck on its send. Restore the buffer.

---

## 6. Cancel on first error

### Why
If one of N parallel calls fails and the whole request will fail anyway, the other N-1 calls are pure waste: they hold connections, add load to dependencies that may already be struggling, and delay your error response. Cancelling them is both faster and kinder.

### The pattern
1. Derive `ctx, cancel := context.WithCancel(ctx)` and `defer cancel()`.
2. Pass *that* `ctx` to every call.
3. On the first error: record it once, then `cancel()`.
4. Wait for **all** goroutines before returning, so nothing outlives the function.

`golang.org/x/sync/errgroup` packages exactly this:

```go
g, ctx := errgroup.WithContext(ctx)
for _, id := range ids {
	g.Go(func() error {
		return warmCache(ctx, id)
	})
}
return g.Wait() // first error; ctx was cancelled when it happened
```

### Gotchas
- **Sibling errors are noise.** After you cancel, the other calls return `context.Canceled`. Report the *first* error, and don't log the rest as separate failures.
- **Partial results.** Some endpoints prefer "return what succeeded" over "fail everything". That's a product decision: then you collect errors per item instead of cancelling.
- **Cancellation is cooperative.** `cancel()` only helps if the calls take `ctx` and honour it (`db.QueryContext`, `http.NewRequestWithContext`). A function that ignores its context runs to the end regardless.
- **Don't start what you'll cancel.** With a concurrency limit, stop launching new calls once the context is done, not just cancel the running ones.

### Hedged requests (`FirstSuccess`)
The mirror image: start the same request on several replicas and take the first *success*, cancelling the rest. It cuts tail latency, at the cost of extra load. In practice:
- hedge only **idempotent** reads;
- send the second attempt only after a delay (say, your p95 latency), not immediately, so most requests cost one call;
- cap how many hedges are in flight, or a slow backend will see its load double exactly when it is struggling.

**Drill:** add `func FetchAllLimit(ctx context.Context, ids []string, limit int, fetch func(context.Context, string) (string, error)) ([]string, error)` to `exercise/ctx.go`: like `FetchAll`, but at most `limit` fetches at once using a semaphore channel, and it stops *launching* fetches once the context is done (acquire with a `select` on `sem <- struct{}{}` and `ctx.Done()`, and also check `ctx.Err()` before each launch, because `select` picks randomly when both are ready). Test it with 100 ids, `limit` 4, the first id failing immediately and the rest sleeping 5 ms via `sleepCtx` from section 3 (copy it into the test file): count calls with an `atomic.Int32` and assert the error is returned and far fewer than 100 fetches started.

---

## Further reading
- [Go blog: Go concurrency patterns: context](https://go.dev/blog/context)
- [Go blog: Contexts and structs](https://go.dev/blog/context-and-structs)
- [Go blog: Go concurrency patterns: pipelines and cancellation](https://go.dev/blog/pipelines)
- [`context` package docs](https://pkg.go.dev/context)
- [`net/http`: `Request.Context`](https://pkg.go.dev/net/http#Request.Context)
- [`errgroup` package docs](https://pkg.go.dev/golang.org/x/sync/errgroup)
- [`net/http/pprof` package docs](https://pkg.go.dev/net/http/pprof)

Back to [the lesson](README.md).
