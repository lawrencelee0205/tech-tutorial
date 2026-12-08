# 010 · Deep dive: Profiling with pprof

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/` you can check with the lesson's command, `go test ./3-advanced/010-profiling-with-pprof/exercise/` (run it **without** `-race` so the budget tests don't skip).

Contents:
1. [Benchmarks](#1-benchmarks)
2. [Why allocations matter](#2-why-allocations-matter)
3. [Escape analysis](#3-escape-analysis)
4. [pprof](#4-pprof)
5. [Budgets in tests](#5-budgets-in-tests)

---

## 1. Benchmarks

### How `b.N` works
The test runner calls your benchmark function several times with a growing `b.N` (1, then larger) until one run lasts at least `-benchtime` (default 1 s). The reported `ns/op` is the time of that last run divided by `b.N`. Two consequences:

- **Everything outside the loop runs several times too.** Keep setup cheap, or call `b.ResetTimer()` after it, as `BenchmarkJoinInts` does.
- **Each iteration must do the same work.** If iteration 2 is cheaper because iteration 1 warmed a cache you didn't mean to warm, the number lies.

`b.StopTimer()`/`b.StartTimer()` exist for per-iteration setup, but they are slow themselves; calling them on every iteration of a fast function distorts the result. Prefer preparing inputs before the loop.

### The flags you actually use

| Flag | Effect |
|---|---|
| `-bench=JoinInts` | run benchmarks whose name matches the regex (`.` = all) |
| `-run=^$` | run no tests (benchmarks don't run if a test fails) |
| `-benchmem` | add `B/op` and `allocs/op` columns (same as `b.ReportAllocs()` everywhere) |
| `-benchtime=3s` or `-benchtime=500x` | run longer, or exactly 500 iterations |
| `-count=10` | repeat each benchmark 10 times, needed for statistics |
| `-cpu=1,4,8` | run with each `GOMAXPROCS` value; the `-8` suffix in the output is `GOMAXPROCS` |

### Sub-benchmarks: see how cost scales
One input size hides complexity bugs. `b.Run` makes a family:

```go
func BenchmarkJoinIntsSizes(b *testing.B) {
    for _, n := range []int{10, 100, 1000, 10000} {
        ids := testIDs(n, 1_000_000)
        b.Run(strconv.Itoa(n), func(b *testing.B) {
            b.ReportAllocs()
            for i := 0; i < b.N; i++ {
                sinkString = JoinInts(ids, ",")
            }
        })
    }
}
```

If 10× more input costs ~100× more time, you are looking at O(n²), which is exactly what `s +=` produces.

For code that is called from many goroutines at once (a cache, a pool, a lock), `b.RunParallel(func(pb *testing.PB) { for pb.Next() { ... } })` measures throughput under contention.

### Dead-code elimination and sinks
If a result is unused, the compiler may inline the call and delete it. Assigning to a package-level variable (`sinkString`) makes the result observable, so the work stays. Go 1.24 adds `for b.Loop() { ... }`, which handles this and the timer for you, and this module targets Go 1.24, so you can use it. The lesson keeps `for i := 0; i < b.N; i++` because most existing benchmarks you will read use it.

### One run proves nothing: `benchstat`
Benchmark times vary run to run (CPU frequency scaling, other processes, GC timing). Collect several runs of each version and let [`benchstat`](https://pkg.go.dev/golang.org/x/perf/cmd/benchstat) compare them:

```bash
go install golang.org/x/perf/cmd/benchstat@latest   # optional tool, downloads a module

go test -run=^$ -bench=. -benchmem -count=10 ./3-advanced/010-profiling-with-pprof/exercise/ > old.txt
# ...optimise...
go test -run=^$ -bench=. -benchmem -count=10 ./3-advanced/010-profiling-with-pprof/exercise/ > new.txt
benchstat old.txt new.txt
```

benchstat prints the median of each side with its variation (`± 2%`), the change, and a p-value. A `~` instead of a percentage means "no statistically significant difference": your change did nothing measurable, however good it looked in one run.

Gotchas:
- Compare runs from the same machine, back to back. A laptop on battery or running hot gives different numbers.
- Benchmarks in shared CI runners are noisy. Allocation counts are much more stable than times, which is why the lesson budgets allocations (section 5).

**Drill:** add `BenchmarkJoinIntsSizes` (above) to `exercise/perf_test.go` (`strconv` is already imported there). Run `go test -run=^$ -bench=JoinIntsSizes -benchmem ./3-advanced/010-profiling-with-pprof/exercise/` before and after you fix `JoinInts`, and check how `ns/op` grows from 1000 to 10000 in each version. Then confirm the lesson's command still prints `ok`.

---

## 2. Why allocations matter

### Stack vs heap
A value on the **stack** is freed for free when the function returns. A value on the **heap** costs twice: the allocation itself (`runtime.mallocgc` in a CPU profile), and later the garbage collector's work to find out it is dead. GC frequency is driven by how fast you allocate: by default (`GOGC=100`) a cycle starts when the heap has grown by 100% since the last one. More allocation means more GC cycles, more CPU taken from requests, and worse tail latency.

### Common sources and fixes

| Source | Why it allocates | Fix |
|---|---|---|
| `s += x` on strings | strings are immutable; each `+=` copies everything so far | `strings.Builder` with `Grow` |
| `fmt.Sprintf("%d", n)` | boxes `n` into an `interface{}` and builds a new string | `strconv.AppendInt` / `strconv.Itoa` |
| `append` without capacity | grows by reallocating and copying, several times | `make([]T, 0, n)` or `slices.Grow` |
| map without size hint | rehashes into bigger tables as it grows | `make(map[K]V, n)` (fewer allocs, not zero) |
| closures | captured variables move to the heap if the closure escapes | pass values as arguments |
| `string(b)` / `[]byte(s)` | copies the bytes | keep one representation in the hot path |
| `any` / interface params | non-pointer values usually need a heap copy when boxed | concrete types or generics in hot code |

The compiler avoids the copy in a few `[]byte`→`string` cases, notably map lookups `m[string(b)]` and comparisons `string(b) == "x"`, so those are fine as written.

### `strings.Builder` vs `bytes.Buffer`
Both append into a growing `[]byte`. `Builder.String()` hands over its buffer without copying (it's safe because the Builder never writes to bytes it has already handed out), while `bytes.Buffer.String()` copies. Use `Builder` when the result is a `string`. Don't copy a non-zero `Builder` by value: writing to the copy panics.

### `sync.Pool`: reuse instead of allocate
A pool keeps used objects for the next caller:

```go
var bufPool = sync.Pool{
    New: func() any { return new(bytes.Buffer) },
}

func render(v int) string {
    buf := bufPool.Get().(*bytes.Buffer)
    defer bufPool.Put(buf)
    buf.Reset()                         // always reset: it holds the last user's data
    buf.WriteString(strconv.Itoa(v))
    return buf.String()                 // copies, so reusing buf afterwards is safe
}
```

Tradeoffs:
- **The pool may drop everything at any GC.** It's a cache, not a free list; never store something you can't recreate.
- **Store pointers.** Putting a plain `[]byte` into a pool boxes the slice header into an interface, which itself allocates. Pool `*bytes.Buffer` or `*[]byte`.
- **Watch for size bloat.** If one request uses a 10 MB buffer and puts it back, the pool now holds 10 MB for requests that need 1 KB. Drop oversized objects instead of putting them back.
- **It's not free.** For small, short-lived objects a pool can be slower than just allocating. Measure with a benchmark before and after.
- **Use-after-Put is a data race.** Returning `buf.Bytes()` and then putting `buf` back lets the next user overwrite the bytes you returned.

### GC knobs (use after fixing the code, not instead)
- `GOGC=200`: fewer GC cycles, higher peak memory.
- `GOMEMLIMIT=900MiB` (Go 1.19+): a soft memory limit; GC works harder as the heap approaches it. Useful in containers with a hard memory limit.
- `GODEBUG=gctrace=1`: prints one line per GC cycle to stderr, to see how often GC runs.

**Drill:** before switching `UniqueSorted` to the sort-and-compact approach, try the cheapest change first: pre-size the map with `make(map[int]bool, len(xs))` and `out` with `make([]int, 0, len(xs))`. Run the lesson's command and note the allocation count `TestUniqueSortedAllocs` reports. It should drop, but still miss the budget of 2. Use section 4's `-list UniqueSorted` to see which line still allocates, then finish the fix.

---

## 3. Escape analysis

### What the compiler decides
For every value, the compiler asks: can it be proven that this value is not used after the function returns? If yes, it goes on the stack. If not (or the compiler can't prove it), it **escapes** to the heap. You don't choose; you only influence it.

Typical reasons to escape:
- returning a pointer to a local (`return &u`),
- storing a pointer in something that outlives the call (a global, a struct field on the heap, a channel),
- converting to an interface that is passed somewhere the compiler can't see through (most `fmt` calls),
- closures captured by a goroutine or returned from the function,
- `make` with a size not known at compile time, or a value too large for the stack.

### Seeing the decisions

```bash
go build -gcflags=-m ./3-advanced/010-profiling-with-pprof/exercise/
go build -gcflags='-m -m' ./3-advanced/010-profiling-with-pprof/exercise/   # with reasons
```

You get lines like:

```
./perf.go:NN:NN: can inline decimalLen
./perf.go:NN:NN: id escapes to heap
./perf.go:NN:NN: moved to heap: buf
./perf.go:NN:NN: ids does not escape
```

- `escapes to heap`: a value (often an interface conversion) is allocated on the heap.
- `moved to heap: x`: a local *variable* had to live on the heap.
- `does not escape`: good; the parameter or value stays put.

`-gcflags` applies only to the packages named on the command line. Use `-gcflags=all=-m` to see dependencies too (very verbose).

### Inlining interacts with escaping
When a small function is inlined, its body becomes part of the caller, so a value it creates can stay on the caller's stack. That's why `can inline` lines matter. Tricks to "help" the compiler are fragile across Go versions; check `-m` output rather than trusting folklore.

### Gotchas
- **Escape is not always bad.** A long-lived cache entry must live on the heap. Focus on hot paths that a profile pointed at.
- **Pointers are not automatically faster.** Returning a small struct by value often avoids an allocation that `*T` would cause.
- **Debug builds lie.** `-gcflags='all=-N -l'` (used by debuggers) disables optimisations and inlining, so more escapes to the heap. Don't measure allocations in that mode.

**Drill:** run `go build -gcflags=-m` on the exercise package before optimising and find the `escapes to heap` line for the `fmt.Sprintf` argument in `JoinInts`. After your fix, check that your scratch buffer (the `[20]byte`) does *not* appear as `moved to heap`. Then, as an experiment, move the formatting into a helper and call it from `JoinInts`:

```go
//go:noinline
func formatID(id int) []byte {
    var buf [20]byte
    return strconv.AppendInt(buf[:0], int64(id), 10)
}
```

Look again: `moved to heap: buf`, because the returned slice points into `buf`. Watch `TestJoinIntsAllocs` fail. Remove the `//go:noinline` line and check `-m` once more: once the helper is inlined into `JoinInts`, the compiler may be able to keep `buf` on the stack again. That's the inlining interaction from above. Revert when done.

---

## 4. pprof

### Profile types

| Profile | What it samples | Get it in a test | Live endpoint |
|---|---|---|---|
| CPU | where on-CPU time goes (about 100 samples/s) | `-cpuprofile cpu.out` | `/debug/pprof/profile?seconds=30` |
| Heap | allocations, sampled (default about one per 512 KiB) | `-memprofile mem.out` | `/debug/pprof/heap` |
| Allocs | same data as heap, defaults to `alloc_space` | (use `-memprofile`) | `/debug/pprof/allocs` |
| Goroutine | stacks of all current goroutines | n/a | `/debug/pprof/goroutine` |
| Block | time spent waiting on channels, `select`, `sync.Cond`, etc. | `-blockprofile block.out` | `/debug/pprof/block` |
| Mutex | time other goroutines waited on contended locks, by holder | `-mutexprofile mutex.out` | `/debug/pprof/mutex` |
| Execution trace | every scheduler/GC/syscall event, not sampled | `-trace trace.out` | `/debug/pprof/trace?seconds=5` |

The heap profile has four views; pick with `-sample_index`:

| Index | Question |
|---|---|
| `inuse_space` / `inuse_objects` | who holds memory **now** (leaks, big caches) |
| `alloc_space` / `alloc_objects` | who allocated the most **since start** (GC pressure, hot paths) |

Block and mutex profiles are off by default in a running service; enable them with `runtime.SetBlockProfileRate(rate)` and `runtime.SetMutexProfileFraction(rate)`. They add overhead, so pick a sampling rate rather than recording every event. For tests, `-memprofilerate=1` records every allocation (slow, but exact).

A CPU profile only sees time **on** CPU. If requests are slow because they're waiting on a database or a lock, the CPU profile looks idle; reach for the block/mutex profile, the execution trace, or tracing (lesson 011). A goroutine profile whose count keeps rising is the classic goroutine leak signature.

### Reading `top`: flat vs cum

```bash
go tool pprof -top cpu.out
go tool pprof -top -cum cpu.out
```

| Column | Meaning |
|---|---|
| `flat` | time spent in this function's own code |
| `cum` | time in this function **plus everything it called** |

High `flat` = the function itself is expensive. High `cum` with low `flat` = it's a caller of something expensive; follow it down. In the slow `JoinInts` you should see `runtime.memmove` (copying strings) and `runtime.mallocgc` (allocating) near the top. Seeing `runtime.gcBgMarkWorker` or other `runtime.gc*` functions high up means GC is taking real CPU, so look at allocations.

Interactive mode (`go tool pprof cpu.out`) has `top`, `list Regex` (source with per-line costs), `peek Regex` (callers and callees), and `web` (call graph; needs Graphviz installed).

### Flame graphs
`go tool pprof -http=:8081 cpu.out` opens a web UI; choose View → Flame Graph.

- Each box is a function, stacked on its caller (in pprof's web UI the root is at the top and callees hang below).
- **Width = share of samples**, which is all that matters. The horizontal order is not time.
- Look for wide boxes near the leaves: that's where time is actually spent. Then walk toward the root to find which of *your* functions led there.
- Click a box to zoom into that subtree.

### Comparing two profiles
```bash
go tool pprof -top -diff_base=before.out after.out
```
Positive numbers grew, negative shrank. Use this after a regression: profile the old and new versions under the same load.

### Profiling a live service: and its risks
`import _ "net/http/pprof"` registers its handlers on `http.DefaultServeMux` as a side effect of the import. If your public server uses the default mux (`http.ListenAndServe(":8080", nil)`), you've just exposed `/debug/pprof` to the internet:

- `/debug/pprof/cmdline` shows the process's command line (flags may contain secrets),
- goroutine dumps (`?debug=2`) reveal code structure and request data in stack arguments,
- `/debug/pprof/profile?seconds=N` makes the process profile itself, costing CPU, so anyone can load your server.

The safer pattern: use your own mux for public traffic, and serve pprof on a separate loopback-only listener (reach it via `kubectl port-forward` or SSH):

```go
import (
    "log"
    "net/http"
    "net/http/pprof"
)

func startDebugServer() {
    mux := http.NewServeMux()
    mux.HandleFunc("/debug/pprof/", pprof.Index) // also serves /debug/pprof/heap, /goroutine, ...
    mux.HandleFunc("/debug/pprof/cmdline", pprof.Cmdline)
    mux.HandleFunc("/debug/pprof/profile", pprof.Profile)
    mux.HandleFunc("/debug/pprof/symbol", pprof.Symbol)
    mux.HandleFunc("/debug/pprof/trace", pprof.Trace)
    go func() { log.Println(http.ListenAndServe("localhost:6060", mux)) }()
}
```

Importing `net/http/pprof` still registers on the default mux; that's harmless only as long as the default mux is never served publicly.

Then: `go tool pprof http://localhost:6060/debug/pprof/heap`.

### Beyond one-off profiles
- **Continuous profiling** services (Pyroscope, Parca, cloud vendors) collect profiles from production all the time, so "what changed?" becomes a diff, not a reproduction effort.
- **Profile-guided optimisation (PGO)**: since Go 1.21, if a CPU profile named `default.pgo` is in the main package's directory, `go build` uses it (`-pgo=auto` is the default) to inline and optimise hot paths more aggressively. Typical gains are a few percent; it complements, not replaces, fixing hot spots.

**Drill:** with the *slow* `exercise/perf.go`, capture `cpu.out` with the lesson's benchmark command, then `cp cpu.out before.out`. Fix `JoinInts`, capture again, and run `go tool pprof -top -diff_base=before.out cpu.out`. Find `runtime.memmove` and `runtime.mallocgc` in the diff. Then open the flame graph with `-http=:8081` on `before.out` and identify the widest box under `JoinInts`. Finish with the lesson's command printing `ok`, and delete the `.out` files and `exercise.test` binary.

---

## 5. Budgets in tests

### `testing.AllocsPerRun`
```go
allocs := testing.AllocsPerRun(100, func() { sinkString = JoinInts(ids, ",") })
```
It calls `f` once as a warm-up, then 100 more times, and returns the average number of heap allocations per call (always a whole number, even though the type is `float64`). It temporarily sets `GOMAXPROCS` to 1 so other goroutines don't add noise. Allocation counts are far more stable than timings, so they make good regression tests. A timing assertion in a unit test (`if elapsed > 5*time.Millisecond`) is almost always flaky.

### Why `race_on_test.go` and `race_off_test.go` exist
Under `-race`, the race detector's runtime adds its own bookkeeping, and some library behaviour changes too (for example, `sync.Pool` deliberately drops some objects in race mode to shake out bugs). Allocation counts therefore differ from a normal build, and a budget test would fail for reasons unrelated to your code.

Go has no public API to ask "am I built with `-race`?". But the `go` command satisfies the `race` build constraint when `-race` is on, so the lesson uses two files with opposite constraints:

```go
//go:build race
package exercise
const raceEnabled = true
```
```go
//go:build !race
package exercise
const raceEnabled = false
```

Exactly one of them is compiled in any build, so `raceEnabled` is always defined. Because it's a constant, the skipped branch costs nothing. Both files end in `_test.go`, so the constant exists only in test builds and never leaks into the package's API. The standard library uses the same trick internally.

The same pattern works for any build-mode difference: `//go:build linux`, `//go:build integration` with `go test -tags=integration`, and so on.

### Choosing budgets
- Set the budget at the current good value (or slightly above), so a regression fails immediately.
- Allocation counts can change between Go versions (the compiler gets better at keeping things on the stack). Upgrading Go may let you *lower* a budget; a budget that suddenly fails after an upgrade is worth investigating but is rarely your bug.
- Budget the cases that matter: the realistic hot-path size, plus edge cases like empty input that should cost nothing.
- For timing, gate in CI with `benchstat` comparisons on a dedicated, quiet runner, not with unit-test assertions.

**Drill:** add `TestJoinIntsAllocsEmpty` to `exercise/perf_test.go`: skip when `raceEnabled`, then assert `testing.AllocsPerRun(100, func() { sinkString = JoinInts(nil, ",") })` is `0`. Make it pass (add an early `return ""` for empty input if needed). Run the lesson's command (should print `ok`), then run it again with `-race -v` and check that all three budget tests report `SKIP`.

---

## Further reading
- [Go blog: Profiling Go programs](https://go.dev/blog/pprof)
- [Diagnostics (official)](https://go.dev/doc/diagnostics)
- [A guide to the Go garbage collector](https://go.dev/doc/gc-guide)
- [Profile-guided optimization](https://go.dev/doc/pgo)
- [`runtime/pprof`](https://pkg.go.dev/runtime/pprof) and [`net/http/pprof`](https://pkg.go.dev/net/http/pprof)
- [`testing`: benchmarks and `AllocsPerRun`](https://pkg.go.dev/testing)
- [`benchstat`](https://pkg.go.dev/golang.org/x/perf/cmd/benchstat)

Back to [the lesson](README.md).
