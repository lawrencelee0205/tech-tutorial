# 005 · Deep dive: Goroutines and channels

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/` you can check with `go test -race`.

Contents:
1. [Goroutines](#1-goroutines)
2. [Channels](#2-channels)
3. [sync.WaitGroup](#3-syncwaitgroup)
4. [The three shapes: worker pool, fan-in, errgroup](#4-the-three-shapes-worker-pool-fan-in-errgroup)
5. [Bounding concurrency and backpressure](#5-bounding-concurrency-and-backpressure)
6. [Loop variables (Go 1.22+)](#6-loop-variables-go-122)

---

## 1. Goroutines

### What a goroutine is
A goroutine is a function running concurrently with the rest of the program, scheduled by the Go runtime rather than the OS. The runtime multiplexes many goroutines onto a small number of OS threads (at most `GOMAXPROCS` running Go code at once, which defaults to the number of CPUs). A goroutine starts with a small stack (a few KB) that grows and shrinks as needed, so a server can hold tens of thousands of them.

When a goroutine blocks on a channel, a mutex, a network read or `time.Sleep`, the scheduler parks it and runs another one. That is why "one goroutine per request" (what `net/http` does) works well for I/O-bound backends.

### Nothing stops a goroutine for you
There is no way to kill a goroutine from the outside. It ends only when its function returns (or the whole program exits). So every `go` statement needs a planned exit:

| The goroutine ends because... | Example |
|---|---|
| its work is finite | `go func() { defer wg.Done(); results[i] = fn(x) }()` |
| its input channel is closed | `for job := range jobs { ... }` |
| it is told to stop | `case <-ctx.Done(): return` (lesson 006) |

A goroutine with none of these is a **leak**: it holds its stack plus everything it references (buffers, connections) forever. Under load, leaks show up as steadily growing memory and goroutine counts.

### Things that catch people out
- **`main` returning ends everything.** Goroutines still running are killed mid-work, with no deferred calls run. Graceful shutdown means waiting for them first.
- **A panic in any goroutine crashes the whole process.** `recover` only works in the goroutine that panicked, so the HTTP server's own panic recovery does not protect goroutines your handler starts (lesson 007).
- **Fire-and-forget from a handler.** `go audit(r.Context(), ev)` looks harmless, but `r.Context()` is cancelled as soon as the handler returns, so the audit call is usually cancelled before it finishes. Give background work its own context and its own lifetime owner.
- **Starting order is not running order.** `go a(); go b()` does not mean `a` runs first. Only synchronisation (channels, `WaitGroup`, mutexes) gives you ordering.

### Counting goroutines
`runtime.NumGoroutine()` returns how many goroutines exist right now. Exported as a metric, it is the cheapest leak detector you have: a healthy service's count goes up and down with traffic; a leaking one only goes up. In tests, compare the count before and after, allowing a moment for goroutines to finish exiting:

```go
func waitForGoroutines(t *testing.T, max int) {
	t.Helper()
	deadline := time.Now().Add(time.Second)
	for runtime.NumGoroutine() > max {
		if time.Now().After(deadline) {
			t.Fatalf("goroutines = %d, want <= %d (leak?)", runtime.NumGoroutine(), max)
		}
		time.Sleep(5 * time.Millisecond)
	}
}
```

The polling matters: `wg.Wait()` returning means every worker has *called* `wg.Done()`, not that every goroutine has fully exited yet.

**Drill:** add `waitForGoroutines` and a `TestNoLeaks` to `exercise/concurrency_test.go`: record `before := runtime.NumGoroutine()`, run `Map`, drain a `Merge(gen(1, 2), gen(3))`, run a `NewGroup(2)` with a few tasks and `Wait`, then call `waitForGoroutines(t, before)`. It should pass. Now add a case that reads only one value with `<-Merge(gen(1, 2, 3))` and abandons the channel. The test fails: work out which goroutine is stuck on which line, then remove that case. (Lesson 006 shows how a context fixes this.)

---

## 2. Channels

### Unbuffered vs buffered

| | `make(chan T)` (unbuffered) | `make(chan T, n)` (buffered) |
|---|---|---|
| Send blocks until | a receiver takes the value | there is room in the buffer |
| Receive blocks until | a sender offers a value | there is a value in the buffer |
| Gives you | a hand-off: sender knows the receiver has it | decoupling of up to `n` values |

An unbuffered channel is a synchronisation point as much as a pipe. A buffer does not fix a slow consumer; it only delays the moment the producer blocks. Size buffers for a reason ("one slot per sender so nobody blocks", "absorb a short burst"), not to make a deadlock go away.

### Directions are part of the type
```go
func produce(out chan<- int) { out <- 1; close(out) } // send-only
func consume(in <-chan int)  { for v := range in { _ = v } } // receive-only
```
A bidirectional `chan int` converts implicitly to either direction. Returning `<-chan T` (as `Merge` does) means callers *cannot* send on or close your channel: the compiler rejects `close` on a receive-only channel. Use directions on every function boundary; they document ownership.

### Closing is a broadcast
Closing a channel wakes *every* receiver, now and in the future: each gets the zero value and `ok == false`. That makes `close` the standard "no more values" or "stop" signal for many goroutines at once (it is exactly how `ctx.Done()` works).

Rules that follow from the table in the README:
- **Only the sender closes, and only once.** With several senders, a coordinator closes after all of them finish (`wg.Wait(); close(out)`).
- **You never have to close a channel.** It is garbage collected like anything else. Close only when receivers need to know "no more".
- **`len(ch)` is a snapshot.** By the time you act on it, it may be wrong. Don't synchronise on it.

### `select`
`select` waits on several channel operations and runs whichever is ready. If several are ready, it picks one **at random**, so you can't use case order for priority.

```go
select {
case v := <-in:
	handle(v)
case <-ctx.Done():
	return ctx.Err()
default:
	// runs immediately if nothing else is ready: a non-blocking select
}
```

### The nil-channel trick
A nil channel blocks forever, which sounds useless, but in a `select` it means "this case is switched off". That lets one goroutine merge inputs and stop reading each one as it closes:

```go
for a != nil || b != nil {
	select {
	case v, ok := <-a:
		if !ok {
			a = nil // a is closed: disable this case
			continue
		}
		out <- v
	// case v, ok := <-b: same pattern
	}
}
```

The flip side: a channel field you forgot to `make` is nil, and sending to it hangs forever without any error.

**Drill:** add `func Merge2[T any](a, b <-chan T) <-chan T` to `exercise/concurrency.go` that merges two channels with a *single* goroutine using the nil-channel trick, and closes its output when both inputs are closed. Test it with the existing `gen` helper, including `Merge2(gen(), gen(1, 2))` (one input already closed and empty).

---

## 3. sync.WaitGroup

### The contract
A `WaitGroup` is a counter. `Add(n)` increases it, `Done()` decreases it by one, `Wait()` blocks until it reaches zero.

```go
var wg sync.WaitGroup
for _, item := range items {
	wg.Add(1)          // in the parent, BEFORE go
	go func() {
		defer wg.Done() // defer: runs even if process returns early
		process(item)
	}()
}
wg.Wait()
```

### Why `Add` goes before `go`
If you call `wg.Add(1)` *inside* the goroutine, the parent may reach `wg.Wait()` before the goroutine has run at all. The counter is still zero, so `Wait` returns immediately and the caller reads results that aren't there. The `sync` docs state the rule: an `Add` with a positive delta that happens while the counter is zero must happen before `Wait`.

When the count is known up front, one `wg.Add(len(chans))` before the loop is fine too.

### It also publishes memory
The Go memory model guarantees that everything a goroutine did before `wg.Done()` is visible to the goroutine whose `wg.Wait()` returns. That is why `Map` can write `results[i]` from workers and read the slice after `Wait` without a mutex, and why `Group.Wait` can return `g.err`. Reading `results` *before* `Wait` returns would be a data race.

### Gotchas
- **Don't copy a `WaitGroup`.** Pass `*sync.WaitGroup`, or keep it as a field of a struct you only use by pointer (like `*Group`). `go vet` flags copies.
- **A negative counter panics.** Calling `Done` more times than `Add` is a bug that shows up as `sync: negative WaitGroup counter`.
- **`WaitGroup` carries no errors.** For "wait and give me the first error", use `errgroup` (section 4).
- **Newer helper.** Go 1.25 added `wg.Go(func())`, which does the `Add`/`Done` bookkeeping for you. This module declares `go 1.23`, so stick to `Add`/`Done` here.

**Drill:** in your `Group.Go`, move `g.wg.Add(1)` from before the `go` statement to the first line *inside* the goroutine. Run `go test -race -count=200 -run TestGroupWaitsForAll ./2-intermediate/005-goroutines-and-channels/exercise/`. It should fail at least sometimes with "tasks finished before Wait returned" (and the race detector may also complain). Explain the interleaving that causes it, then move `Add` back.

---

## 4. The three shapes: worker pool, fan-in, errgroup

### Worker pool (`Map`)
A fixed number of goroutines pull jobs from one channel. The pool size *is* the concurrency limit, and goroutine count stays at `workers` no matter how many inputs arrive.

Design choices worth noticing:
- **Send indexes, not values.** Workers write `results[i]`, so output order matches input order with no sorting and no lock.
- **The producer closes `jobs`.** That ends every worker's `range` loop. Forget it and `wg.Wait()` blocks forever.
- **An unbuffered `jobs` channel is fine.** The producer simply waits for a free worker. That is backpressure, for free.

A long-lived pool (one started at boot that processes a queue) is a different beast: it needs a shutdown signal (close the job channel or cancel a context) and a decision about jobs still in flight.

### Fan-in (`Merge`)
Many producers, one output. One goroutine per input forwards values; one extra goroutine closes the output after all forwarders are done. Order across inputs is not preserved.

The weak spot is the consumer: if it stops reading early, every forwarder blocks on `out <- v` forever (the leak in section 1's drill). Production versions take a `ctx` and forward with:

```go
select {
case out <- v:
case <-ctx.Done():
	return
}
```

### Group / errgroup (`Group`)
"Run these N tasks, wait for all, tell me the first error." In real code use `golang.org/x/sync/errgroup`:

```go
g, ctx := errgroup.WithContext(ctx)
g.SetLimit(8) // at most 8 tasks at once; g.Go blocks when full
for _, id := range ids {
	g.Go(func() error {
		return refresh(ctx, id) // use the derived ctx, not the parent
	})
}
if err := g.Wait(); err != nil {
	return err
}
```

| errgroup API | What it does |
|---|---|
| `errgroup.WithContext(ctx)` | returns a group plus a ctx that is cancelled on the first error (or when `Wait` returns) |
| `g.Go(f)` | starts `f`; blocks while the limit is reached |
| `g.TryGo(f)` | starts `f` only if a slot is free; reports whether it did |
| `g.SetLimit(n)` | caps concurrent tasks; negative means no limit |
| `g.Wait()` | waits for all, returns the first non-nil error |

### Which shape when?

| Situation | Shape |
|---|---|
| Transform a slice, need results in order | worker pool (`Map`) |
| Several sources produce streams, one consumer | fan-in (`Merge`) |
| N independent calls, fail if any fails | errgroup (`Group`) |
| Background queue processed for the life of the process | long-lived worker pool with shutdown |

### Gotcha: calling `Go` from inside a task
With a limit, a task that itself calls `g.Go` holds one slot while waiting for another. If every slot is held by such a task, nothing ever finishes: deadlock. Keep task trees flat or give nested work its own group.

**Drill:** add `func NewGroupWithContext(ctx context.Context, limit int) (*Group, context.Context)` to the exercise. Store a `cancel context.CancelFunc` field in `Group`, call it inside the `once.Do` that records the first error, and also call it at the end of `Wait` (as errgroup does). Write a test with `NewGroupWithContext(context.Background(), 4)` where three tasks block on `<-ctx.Done()` and a fourth returns an error: `Wait` must return the error and must not hang. (Why does a limit of 2 deadlock this test if the error task is started last?) Keep `NewGroup` working with a nil `cancel`.

---

## 5. Bounding concurrency and backpressure

### Why bound
Every downstream has a limit: a DB pool of 20 connections, a partner API's rate limit, file descriptors, memory. Unbounded fan-out moves your load spike onto them. The bound should come from the scarcest downstream resource, not from how many goroutines Go can handle.

### Two ways to bound

| | Worker pool | Semaphore (buffered channel) |
|---|---|---|
| Goroutines created | exactly `workers` | one per task, but at most `limit` alive |
| Fits | a known list of inputs, a queue | ad-hoc `Go(fn)` calls from many places |
| In this lesson | `Map` | `Group` (`g.sem`) |

The semaphore pattern:

```go
sem := make(chan struct{}, limit)

sem <- struct{}{}        // acquire: blocks while `limit` tasks hold a slot
go func() {
	defer func() { <-sem }() // release, even if work returns early
	work()
}()
```

`struct{}` takes no memory; the channel only counts. For weighted limits (one task costs 5 units, another 1) see `golang.org/x/sync/semaphore`.

### Backpressure vs load shedding
- **Backpressure:** the caller blocks until there is capacity (`Group.Go`). Good inside a batch job: it just runs slower.
- **Load shedding:** when full, refuse immediately (`TryGo`, or a `select` with `default`). Good at an HTTP edge: answer `429` or `503` quickly instead of queueing requests until they time out anyway.

```go
select {
case sem <- struct{}{}:
	defer func() { <-sem }()
	serve(w, r)
default:
	http.Error(w, "busy, retry later", http.StatusServiceUnavailable)
}
```

### Bound the input, too
A limit of 10 concurrent calls doesn't help if one request can ask for 50,000 items: it just takes forever while holding a connection. Cap request sizes at the edge (item counts, `http.MaxBytesReader` on bodies) as well as concurrency inside.

### Release on every path
A slot that is acquired and never released shrinks your capacity permanently, and after `limit` such bugs everything blocks. Always release with `defer`, right after acquiring.

**Drill:** add `func (g *Group) TryGo(fn func() error) bool` to the exercise: it tries to acquire `g.sem` with a `select` and `default`, returns `false` immediately if the group is full, and otherwise behaves like `Go`. Test it with `NewGroup(1)`: start a task with `Go` that blocks on a `release` channel, assert `TryGo` returns `false`, `close(release)`, call `Wait`, then assert `TryGo` returns `true` and `Wait` again.

---

## 6. Loop variables (Go 1.22+)

### The old bug
Before Go 1.22, a `for` loop had *one* variable shared by all iterations. Goroutines that captured it usually saw the last value:

```go
// Pre-1.22 semantics
for i := 0; i < 3; i++ {
	go func() { fmt.Println(i) }() // often printed 3 3 3
}
```

The fix was to make a copy per iteration (`i := i`) or pass the value as an argument (`go func(i int) { ... }(i)`). You'll see both in older code, and the argument style in `solution/` `Merge` still works fine today.

### What changed
Since Go 1.22, each iteration of a `for` loop (both three-clause and `range`) gets a fresh variable. Capturing it in a closure or taking its address (`&v`) is now safe. The new semantics apply based on the `go` line in `go.mod`: modules declaring `go 1.22` or later get them. This module says `go 1.23`, so the lesson code relies on it.

```go
for i, id := range ids {
	g.Go(func() error {
		return fetch(id, &results[i]) // i and id are per-iteration: safe since 1.22
	})
}
```

### Related additions
- Go 1.22: `for i := range 10` ranges over an integer (0..9).
- Go 1.23: `range` over iterator functions (`iter.Seq`), used by `maps.Keys`, `slices.All` and friends.

### What it does *not* fix
Per-iteration variables stop the capture bug, not data races. Goroutines appending to a shared slice or writing a shared map still race; writing *distinct* indexes of a pre-sized slice does not.

**Drill:** add `TestGroupLoopVariable` to the exercise tests: create `seen := make([]bool, 20)`, loop `for i := range 20` and call `g.Go(func() error { seen[i] = true; return nil })` on a `NewGroup(4)`, `Wait`, then assert every element is `true`. Run it with `-race`: it passes because each task writes its own index and `Wait` publishes the writes. Then change it to append `i` to a shared `[]int` instead and watch `-race` report it. Revert.

---

## Further reading
- [Go blog: Go concurrency patterns: pipelines and cancellation](https://go.dev/blog/pipelines)
- [Go blog: Share memory by communicating](https://go.dev/blog/codelab-share)
- [Go blog: Fixing for loops in Go 1.22](https://go.dev/blog/loopvar-preview)
- [Go blog: Introducing the Go race detector](https://go.dev/blog/race-detector)
- [Effective Go: concurrency](https://go.dev/doc/effective_go#concurrency)
- [The Go Memory Model](https://go.dev/ref/mem)
- [`sync` package docs](https://pkg.go.dev/sync)
- [`errgroup` package docs](https://pkg.go.dev/golang.org/x/sync/errgroup)

Back to [the lesson](README.md).
