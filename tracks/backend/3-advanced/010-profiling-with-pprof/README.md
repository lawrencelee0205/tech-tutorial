# 010 · Profiling with pprof

> Track: `backend` · Level: advanced · Time: ~30 min

## Why it matters (2 min)
"The service is slow" or "memory keeps growing" is a guess until you measure. Engineers (and AI assistants) are reliably wrong about where time goes; a profile tells you in seconds. Deciding *whether* a speed-up is worth the complexity, and setting budgets that keep it from regressing, is the engineering judgment; pprof just removes the guessing.

## Core concepts (8–10 min)

**Benchmarks** measure one function in isolation:

```go
func BenchmarkJoinInts(b *testing.B) {
    ids := testIDs(1000, 1_000_000)
    b.ReportAllocs()
    for i := 0; i < b.N; i++ { sinkString = JoinInts(ids, ",") }   // assign to a sink so it isn't optimised away
}
```

```
BenchmarkJoinInts-8    3000    412000 ns/op    5300000 B/op    2999 allocs/op
                       runs    time per call   bytes per call  heap allocations per call
```

Compare before/after with [`benchstat`](https://pkg.go.dev/golang.org/x/perf/cmd/benchstat) over several runs (`-count=10`), never a single run.

**Why allocations matter.** Each heap allocation costs CPU now and garbage-collector work later; in a hot path, allocations are often the main cost. Common sources: `+=` on strings, `fmt.Sprintf`, converting values to `interface{}`, growing slices and maps without a size hint, closures that capture variables, `[]byte`↔`string` conversions.

**Escape analysis.** The compiler keeps a value on the stack (free) unless it might outlive the function. See its decisions with `go build -gcflags=-m`.

**pprof** samples where CPU time and memory go:

| Profile | How to get it | Answers |
|---|---|---|
| CPU | `go test -bench=. -cpuprofile cpu.out` | where is time spent? |
| Heap | `go test -bench=. -memprofile mem.out` | who allocates (`-sample_index=alloc_space`) / who holds memory (`inuse_space`)? |
| Live service | `import _ "net/http/pprof"` then `go tool pprof http://localhost:6060/debug/pprof/profile?seconds=30` | same, in production |

Then `go tool pprof -top cpu.out`, `-list FuncName` for line-level detail, or `-http=:8081` for a flame graph. Only expose `/debug/pprof` on an internal port: it leaks internals and costs CPU.

**Budgets in tests.** `testing.AllocsPerRun(100, f)` returns the average allocations per call, so a test can fail when someone reintroduces an allocation in a hot path.

## Hands-on (10–15 min)
`exercise/perf.go` has two correct but slow functions. Correctness tests pass; the allocation budget tests (≤ 2 allocs per call) fail. Profile, then optimise until everything passes:

```bash
cd tracks/backend
go test ./3-advanced/010-profiling-with-pprof/exercise/                       # see the budget failures
go test -run=^$ -bench=. -benchmem -cpuprofile cpu.out -memprofile mem.out ./3-advanced/010-profiling-with-pprof/exercise/
go tool pprof -top cpu.out
go tool pprof -sample_index=alloc_space -list JoinInts mem.out
```

`-run=^$` skips the tests, because benchmarks don't run at all when a test fails. Done = the first command prints `ok`. Run it **without** `-race`: race instrumentation changes allocation counts, so the budget tests skip themselves under `-race`. Record the benchmark numbers before and after. Stuck for 10+ minutes? Look at `solution/`. Delete `cpu.out`, `mem.out` and any `*.test` binary afterwards.

## Check yourself
1. `JoinInts` with `s +=` is O(n²) in bytes copied. Why?
2. Why does the benchmark assign the result to a package-level `sinkString`?
3. Your service's p99 latency doubled after a deploy. CPU or heap profile first, and from where?

<details>
<summary>Answers</summary>

1. Strings are immutable, so every `+=` allocates a new string and copies everything built so far: 1 + 2 + ... + n chunks ≈ n²/2. `strings.Builder` appends into one growing (or pre-sized) buffer.
2. If the result is never used, the compiler may inline the call and eliminate it as dead code, and you benchmark nothing. A package-level sink forces the work to happen.
3. Grab a CPU profile from a production instance via `/debug/pprof/profile` (or your continuous profiler) and diff it against one from the previous version: `go tool pprof -diff_base old.out new.out`. Check GC time too: if allocations went up, GC shows up in the CPU profile and the heap profile (`alloc_space`) tells you who is allocating.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (benchmarks, allocations, escape analysis, pprof, budgets in tests), each with a drill
- [Go blog: Profiling Go programs](https://go.dev/blog/pprof)
- [Diagnostics (official)](https://go.dev/doc/diagnostics)
- [A guide to the Go garbage collector](https://go.dev/doc/gc-guide)

## Next
→ [011 · Distributed tracing with OpenTelemetry](../011-distributed-tracing-with-otel/)
