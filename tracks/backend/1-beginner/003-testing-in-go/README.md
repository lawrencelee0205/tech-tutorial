# 003 · Testing in Go

> Track: `backend` · Level: beginner · Time: ~25 min

## Why it matters (2 min)
Go has no test framework to choose: `go test` is the framework, and almost every Go codebase uses the same handful of patterns. Learn them once and you can read any project's tests. AI tools write tests fast, but deciding *what* to fake, which edge cases matter, and whether a test checks behaviour or only repeats the implementation is still your call.

## Core concepts (8–10 min)

**Test files and functions.** `foo_test.go` next to `foo.go`, functions named `TestXxx(t *testing.T)`. `t.Errorf` records a failure and continues; `t.Fatalf` stops this test.

**Table-driven tests + subtests.** The Go idiom. One table, one loop, one `t.Run` per row:

```go
tests := []struct{ name, in, want string }{
    {"simple", "Hello World", "hello-world"},
    {"empty", "", ""},
}
for _, tt := range tests {
    t.Run(tt.name, func(t *testing.T) {
        if got := Slugify(tt.in); got != tt.want {
            t.Errorf("Slugify(%q) = %q, want %q", tt.in, got, tt.want)
        }
    })
}
```

Run one row: `go test -run 'TestSlugify/empty'`. Write failure messages as `got X, want Y` with the input, so a CI log is enough to debug.

**Fakes via interfaces.** No mocking library needed. Depend on a small interface, and in tests pass a hand-written fake that can also record calls:

```go
type fakeRates struct{ rates map[string]float64; calls int }
func (f *fakeRates) Rate(c string) (float64, error) { f.calls++; ... }
```

Prefer fakes (real, simple behaviour) over mocks that assert exact call sequences: those break on every refactor.

**Helpers.** Call `t.Helper()` first in a helper so failures report the caller's line. Use `t.Cleanup(fn)` instead of `defer` in helpers.

**testdata/.** The `go` tool ignores directories named `testdata`, and tests run with the package directory as the working directory, so `os.Open("testdata/orders.csv")` just works. Use it for fixtures and golden files.

**Benchmarks and coverage.**

| Command | What it does |
|---|---|
| `go test -run TestConvert ./...` | run matching tests only |
| `go test -race ./...` | detect data races |
| `go test -bench=. -benchmem` | run `BenchmarkXxx` with allocation stats |
| `go test -cover` / `-coverprofile=c.out` then `go tool cover -html=c.out` | coverage summary / line-by-line view |

Coverage tells you what is *not* tested; a high number does not mean the right things are tested.

## Hands-on (10–15 min)
Read `exercise/shop_test.go` first: it uses every pattern above. Then implement `Slugify`, `Convert`, `ParseOrders` and `Total` in `exercise/shop.go`.

```bash
cd tracks/backend
go test -race ./1-beginner/003-testing-in-go/exercise/
go test -cover -bench=. -benchmem ./1-beginner/003-testing-in-go/exercise/
```

Done = `ok`. Then add your own table row that fails (try `"Crème brûlée"`), decide what the right slug is, and fix the code or the test. Stuck for 10+ minutes? Look at `solution/`.

## Check yourself
1. Why use `t.Run` per table row instead of one loop with `t.Errorf`?
2. In `TestConvert`, why does the fake count calls?
3. Why `t.Helper()` in `openTestdata`?

<details>
<summary>Answers</summary>

1. Each row gets a name in the output, can be run alone with `-run`, and a `t.Fatalf` in one row doesn't stop the others. Subtests can also run in parallel with `t.Parallel()`.
2. To test *behaviour* that isn't visible in the return value: converting USD should not hit the FX API (cost, latency, rate limits). Output alone can't show that.
3. Without it, a failed `os.Open` reports the line inside the helper, which is the same for every caller. With it, the failure points at the test that called it.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (test files, table-driven tests, fakes, helpers, testdata and fuzzing, benchmarks and coverage), each with a drill
- [Go wiki: table-driven tests](https://go.dev/wiki/TableDrivenTests)
- [`testing` package docs](https://pkg.go.dev/testing)
- [Go blog: the cover story](https://go.dev/blog/cover)

## Next
→ [004 · Errors and structured logging](../004-errors-and-structured-logging/)
