# 005 · Goroutines and channels

> Track: `backend` · Level: intermediate · Time: ~30 min

## Why it matters (2 min)
Backends spend most of their time waiting on I/O, so doing independent calls concurrently is the cheapest latency win you have. Go makes starting concurrency trivial (`go f()`), which makes it just as easy to start *too much*: 10,000 goroutines hammering a database with a pool of 20 connections is an outage, not a speed-up. Choosing the bound, the shape, and who closes what is the human part.

## Core concepts (8–10 min)

**Goroutines** are cheap (a few KB of stack), but not free, and nothing stops them for you. Every `go` statement needs an answer to "how does this goroutine end?"

**Channels** pass values between goroutines and synchronise them. Rules worth memorising:

| Operation | nil channel | closed channel |
|---|---|---|
| send | blocks forever | **panics** |
| receive | blocks forever | returns zero value immediately (`v, ok` gives `ok == false`) |
| close | panics | panics |

So: **only the sender closes**, exactly once, and `for v := range ch` ends when the channel is closed.

**`sync.WaitGroup`** waits for a set of goroutines: `wg.Add(1)` *before* `go`, `defer wg.Done()` inside, `wg.Wait()` to block.

**The three shapes in this lesson:**

```
Worker pool (bounded)      Fan-in (merge)          Group (errgroup)
jobs ──► [w1 w2 w3]        ch1 ─┐                  g.Go(task) ×N, ≤ limit at once
           │ results       ch2 ─┼──► out           g.Wait() → first error
                           ch3 ─┘
```

**Bounding concurrency** with a buffered channel used as a semaphore:

```go
sem := make(chan struct{}, 10)
sem <- struct{}{}        // acquire: blocks when 10 are in flight
go func() { defer func() { <-sem }(); work() }()
```

Blocking the *caller* when the limit is reached is backpressure: the producer slows down instead of piling up unbounded goroutines.

**Go 1.22+ loop variables** are per-iteration, so `go func() { use(i) }()` inside a `for` loop is now safe (it was a classic bug before).

## Hands-on (10–15 min)
Implement `Map` (worker pool), `Merge` (fan-in) and `Group` (an errgroup-like type with a concurrency limit) in `exercise/concurrency.go`.

```bash
cd tracks/backend
go test -race ./2-intermediate/005-goroutines-and-channels/exercise/
```

Done = `ok` **with `-race`**. Stuck for 10+ minutes? Look at `solution/`. In real code use [`golang.org/x/sync/errgroup`](https://pkg.go.dev/golang.org/x/sync/errgroup) (`SetLimit` gives you the bound).

## Check yourself
1. In `Merge`, why does a separate goroutine call `close(out)` after `wg.Wait()`, instead of each input goroutine closing it?
2. Your service calls a downstream API once per item in a request, using one goroutine per item. A client sends 50,000 items. What happens, and what's the fix?
3. Why is it safe for `Map`'s workers to write `results[i]` without a mutex?

<details>
<summary>Answers</summary>

1. Closing a closed channel panics, and sending on one panics too. Only after *all* senders are done is it safe to close, and exactly one place must do it.
2. 50,000 concurrent calls: you exhaust file descriptors or connection pools, trip the downstream's rate limit, and probably cause an incident for them too. Bound it (worker pool or semaphore), and also cap the request size at the API edge.
3. Each index is written by exactly one goroutine, and different slice elements are different memory locations. `wg.Wait()` then makes all writes visible to the caller. Appending to a shared slice would be a race.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (goroutines, channels, WaitGroup, the three shapes, bounding concurrency, loop variables), each with a drill
- [Go blog: Pipelines and cancellation](https://go.dev/blog/pipelines)
- [Go memory model](https://go.dev/ref/mem)

## Next
→ [006 · Context and cancellation](../006-context-and-cancellation/)
