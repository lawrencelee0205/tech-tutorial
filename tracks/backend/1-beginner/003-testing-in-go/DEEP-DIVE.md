# 003 · Deep dive: Testing in Go

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/` you can check with `go test -race`.

Contents:
1. [Test files and functions](#1-test-files-and-functions)
2. [Table-driven tests and subtests](#2-table-driven-tests-and-subtests)
3. [Fakes via interfaces](#3-fakes-via-interfaces)
4. [Helpers and cleanup](#4-helpers-and-cleanup)
5. [testdata and fuzzing](#5-testdata-and-fuzzing)
6. [Benchmarks and coverage](#6-benchmarks-and-coverage)

---

## 1. Test files and functions

### What `go test` actually does
For each package, `go test` compiles the package together with its `_test.go` files into a temporary test binary, runs it with the package's source directory as the working directory, and reports the result. Files ending in `_test.go` are never part of a normal `go build`.

The binary runs functions with these signatures:

| Function | Signature | Run by |
|---|---|---|
| Test | `func TestXxx(t *testing.T)` | `go test` |
| Benchmark | `func BenchmarkXxx(b *testing.B)` | `go test -bench=...` |
| Fuzz | `func FuzzXxx(f *testing.F)` | seed inputs always; random inputs with `-fuzz=...` |
| Example | `func ExampleXxx()` | `go test`, if it has an `// Output:` comment |

`Xxx` must not start with a lowercase letter: `Testslugify` is not a test and never runs. `go vet` reports the malformed name, but it's easy to miss.

`go test` also runs a small, high-confidence subset of `go vet` checks first (bad `Printf` verbs, misuse of `errors.As`, and a few others). A vet failure fails the test run.

### Reporting: `Error` vs `Fatal` vs `Log`

| Method | Records failure? | Stops this test? |
|---|---|---|
| `t.Log` / `t.Logf` | no (printed only on failure or with `-v`) | no |
| `t.Error` / `t.Errorf` | yes | no |
| `t.Fatal` / `t.Fatalf` | yes | yes |
| `t.Skip` / `t.Skipf` | no, marks as skipped | yes |

`t.Fatal` stops the test by calling `runtime.Goexit`, so it only works on the test's own goroutine. Calling it from a goroutine you started is a bug (`go vet` warns about it). In goroutines, use `t.Error` and return.

### Same package or `_test` package?
A test file in the same directory can declare either:
- `package exercise`: white-box. Tests see unexported names. This lesson uses it.
- `package exercise_test`: black-box. Tests import the package and see only the exported API, exactly like a real caller. Good for checking that your API is usable from outside.

Both kinds can live side by side in one directory.

### Examples are documentation that can't rot
```go
func ExampleTotal() {
    fmt.Println(Total([]Order{{"A1", 100}, {"A2", 250}}))
    // Output: 350
}
```

`go test` runs it and compares stdout with the `// Output:` comment (ignoring leading and trailing space). `go doc` and pkg.go.dev show it next to `Total`. An example without an `// Output:` comment is compiled but not run.

### Useful flags

| Flag | Effect |
|---|---|
| `-v` | print every test name and its logs |
| `-run 'Regex'` | only tests matching; `/` separates subtest levels |
| `-count=1` | don't use cached results |
| `-shuffle=on` | run tests in random order, which surfaces hidden dependencies between tests |
| `-failfast` | stop after the first failure |
| `-short` | sets `testing.Short()`; skip slow tests with it |
| `-timeout 30s` | fail if the binary runs longer (default 10 minutes) |

**Drill:** add an `ExampleSlugify` to `exercise/shop_test.go` that prints `Slugify("Hello, World!")` with `// Output: hello-world` (you'll need to import `fmt`). Run `go test -run Example -v` and see it listed. Then change the expected output to something wrong and read the failure message.

---

## 2. Table-driven tests and subtests

### Anatomy
`TestSlugify` has three parts:
1. **The table**: a slice of anonymous structs, one row per case. Adding a case is one line.
2. **The loop**: `for _, tt := range tests`.
3. **The subtest**: `t.Run(tt.name, func(t *testing.T) { ... })`. Note the inner `t` shadows the outer one; always use the inner one inside.

### Subtest names
`t.Run` rewrites spaces to underscores, so the row `"trims separators"` runs as `TestSlugify/trims_separators`. The `-run` flag takes one regular expression per level, separated by `/`:

```bash
go test -run 'TestSlugify/trims' -v      # rows whose name contains "trims"
go test -run 'TestSlugify/^empty$' -v    # exactly the "empty" row
go test -run '/symbols' -v               # any test's subtest matching "symbols"
```

### Parallel subtests
```go
for _, tt := range tests {
    t.Run(tt.name, func(t *testing.T) {
        t.Parallel()
        if got := Slugify(tt.in); got != tt.want {
            t.Errorf("Slugify(%q) = %q, want %q", tt.in, got, tt.want)
        }
    })
}
```

How it behaves:
- `t.Parallel()` pauses the subtest. All paused subtests resume together once the parent's function body has returned, and run alongside each other (up to `-parallel`, which defaults to `GOMAXPROCS`).
- Since Go 1.22, each loop iteration has its own `tt`, so the old `tt := tt` line is no longer needed. This module is on Go 1.24.
- Parallel subtests must not share mutable state. Pure functions like `Slugify` are perfect; anything with a shared fake is not (see section 3).

### Good failure messages
The Go convention is `Func(input) = got, want want`:

```go
t.Errorf("Slugify(%q) = %q, want %q", tt.in, got, tt.want)
```

- `%q` shows quotes and escapes, so `""`, `" "` and `"\t"` look different in the log.
- Put *got* before *want*, always, so readers never have to check which is which.
- Include the input. A CI log line like `Slugify("100% Go") = "100go", want "100-go"` needs no debugger.

### Comparing values
- `==` works for comparable types (numbers, strings, structs of those).
- `reflect.DeepEqual` works for anything, but treats a `nil` slice and an empty slice as **different**. `TestParseOrders` uses it, so `ParseOrders` returning `[]Order{}` vs `nil` for a header-only file matters.
- `slices.Equal` (Go 1.21+) treats `nil` and empty as equal and needs a comparable element type. `Order` qualifies.
- `maps.Equal` (Go 1.21+) does the same for maps.

**Drill:** add `t.Parallel()` to the subtest in `TestSlugify` and add three rows: `{"accents", "Crème brûlée", "cr-me-br-l-e"}`, `{"non-latin only", "日本語", ""}` and `{"tabs and newlines", "a\tb\nc", "a-b-c"}`. The first expectation follows the spec in the `Slugify` doc comment (ASCII letters and digits only). Run `go test -race -run TestSlugify -v` and confirm the rows run in parallel (look for `PAUSE` and `CONT` in the output).

---

## 3. Fakes via interfaces

### Test doubles, by name

| Kind | What it does | In this lesson |
|---|---|---|
| Dummy | passed but never used | |
| Stub | returns canned answers | |
| Fake | a simple working implementation | `fakeRates` with its `rates` map |
| Spy | a fake or stub that records calls | `fakeRates.calls` |
| Mock | pre-programmed with expected calls; fails on unexpected ones | (none; usually from a library) |

Go codebases lean on fakes and spies written by hand. They're ordinary code, they read clearly, and they don't break when you refactor *how* the code calls them, only when the behaviour changes.

### The seam is the interface
`Convert` takes a `RateSource`, not a concrete HTTP client. That one decision is what makes it testable. The interface:
- is **defined where it's used** (next to `Convert`), not next to the production FX client;
- is **small** (one method), so a fake is a few lines;
- has a **compile-time check** in the test: `var _ RateSource = (*fakeRates)(nil)`.

### Injecting failures
A fake is also how you test error paths that are hard to trigger for real:

```go
type failingRates struct{ err error }

func (f failingRates) Rate(string) (float64, error) { return 0, f.err }
```

`Convert(failingRates{err: errors.New("fx api: 503")}, 1000, "EUR")` lets you check that the error is wrapped with the currency code, without a flaky network.

### Gotcha: shared fakes and parallel tests
`TestConvert` creates one `fake` and shares it between four subtests. That's fine while they run one after another. Add `t.Parallel()` and two problems appear:
1. `f.calls++` runs on several goroutines at once: a data race.
2. `"USD skips the lookup"` reads `fake.calls` before and after. Other subtests can bump it in between, so the check becomes flaky even without the race.

Fixes, best first: give each subtest its own fake; or protect the counter (`sync.Mutex` or `atomic.Int64`) *and* stop comparing global counts.

### Faking HTTP dependencies
When the real dependency is an HTTP API, you can also fake at the network level with `httptest.NewServer` and point your real client at `srv.URL`. That tests your request building and response parsing too. Use it for the production `RateSource` implementation's own tests; use an interface fake for everything that merely *uses* a `RateSource`.

**Drill:** add `t.Parallel()` as the first line of each of the four subtests in `TestConvert` and run `go test -race -count=5 -run TestConvert`. Read the race report. Then fix it by creating a fresh `&fakeRates{...}` inside each subtest, and confirm the race is gone.

---

## 4. Helpers and cleanup

### `t.Helper()`
When a test fails, the log line shows the file and line of the `t.Errorf`/`t.Fatalf` call. In a helper, that's always the same line inside the helper. `t.Helper()` marks the function as a helper, so the reported line becomes the *caller's* line instead. Call it first, in every helper that can fail.

### `t.Cleanup` vs `defer`
```go
func openTestdata(t *testing.T, name string) *os.File {
    t.Helper()
    f, err := os.Open("testdata/" + name)
    if err != nil {
        t.Fatalf("open %s: %v", name, err)
    }
    t.Cleanup(func() { f.Close() })
    return f
}
```

A `defer f.Close()` here would close the file as soon as `openTestdata` returns, before the test reads it. `t.Cleanup` registers the function to run when the **test** (including its subtests) finishes. Cleanups run in last-registered, first-run order, like defers.

### Built-in helpers that use Cleanup

| Helper | Gives you | Cleans up |
|---|---|---|
| `t.TempDir()` | a fresh empty directory | removes it and its contents |
| `t.Setenv(k, v)` (Go 1.17+) | sets an environment variable | restores the old value |

`t.Setenv` changes process-wide state, so it panics in tests that call `t.Parallel()`.

### Helpers that return errors vs helpers that fail
Two styles:
- `mustX(t, ...)` takes `t`, calls `t.Fatalf` on failure, returns the value. Short tests, used for setup that "can't" fail.
- A plain helper that returns `(value, error)` lets the test decide. Use it when the error itself is what you're testing.

Don't call `t.Fatal` inside a helper that runs on another goroutine (section 1).

### `TestMain` for package-wide setup
```go
func TestMain(m *testing.M) {
    // setup that every test in the package needs (e.g. start a database container)
    code := m.Run()
    // teardown
    os.Exit(code)
}
```

Use it rarely. Per-test setup with helpers keeps tests independent; `TestMain` state is shared by every test in the package. (Since Go 1.15 you can also just `return` from `TestMain` without `os.Exit`, but the explicit form is still common.)

**Drill:** write `func assertOrders(t *testing.T, got, want []Order)` in `exercise/shop_test.go` that uses `slices.Equal` and reports both slices with `t.Errorf`. Use it in `TestParseOrders` in place of the `reflect.DeepEqual` check. Change one expected amount to make it fail and note the reported line; then delete the `t.Helper()` call, rerun, and see the line move into the helper. Put `t.Helper()` back and fix the amount.

---

## 5. testdata and fuzzing

### The `testdata` directory
- The `go` tool ignores directories named `testdata` (and any directory starting with `.` or `_`) when looking for packages, so fixture files there never get compiled.
- Tests run with the package's source directory as the working directory, so `os.Open("testdata/orders.csv")` works no matter where you ran `go test` from.
- Use `filepath.Join("testdata", name)` if you build paths from parts; it uses the right separator on every OS.

Keep fixtures small and named after what they test: `bad_amount.csv` tells you the case before you open it.

### Golden files
For outputs too big to write inline (rendered HTML, a generated report), store the expected output in `testdata/*.golden` and compare. A flag regenerates them when the change is intended:

```go
var update = flag.Bool("update", false, "rewrite golden files")

func TestReport(t *testing.T) {
    got := renderReport()
    golden := filepath.Join("testdata", "report.golden")
    if *update {
        if err := os.WriteFile(golden, got, 0o644); err != nil {
            t.Fatal(err)
        }
    }
    want, err := os.ReadFile(golden)
    if err != nil {
        t.Fatal(err)
    }
    if !bytes.Equal(got, want) {
        t.Errorf("report differs from %s; run with -update if the change is intended", golden)
    }
}
```

Run `go test ./pkg -update` and **review the diff** before committing. The danger of golden files is updating them without reading them.

### Fuzzing (Go 1.18+)
Table tests check the cases you thought of. A fuzz test checks *properties* against inputs the fuzzer invents:

```go
func FuzzSlugify(f *testing.F) {
    f.Add("Hello, World!") // seed corpus
    f.Add("  --Go 1.23--  ")
    f.Fuzz(func(t *testing.T, s string) {
        got := Slugify(s)
        if strings.HasPrefix(got, "-") || strings.HasSuffix(got, "-") {
            t.Errorf("Slugify(%q) = %q: leading or trailing dash", s, got)
        }
    })
}
```

How it fits together:
- Plain `go test` runs the fuzz function once per seed (`f.Add` values plus files in `testdata/fuzz/FuzzSlugify/`). It's a normal regression test.
- `go test -fuzz=FuzzSlugify -fuzztime=30s` generates new inputs. It works on one package and one fuzz target at a time.
- When it finds a failing input, it writes it to `testdata/fuzz/FuzzSlugify/<hash>`. Commit that file: from then on, plain `go test` replays it forever.

Good properties to fuzz: "never panics", "output only contains allowed characters", "idempotent" (`f(f(x)) == f(x)`), "round-trips" (`Parse(Format(x)) == x`). Parsers like `ParseOrders` are classic fuzz targets.

**Drill:** add the `FuzzSlugify` above to `exercise/shop_test.go` and extend it with three more properties: the output contains only `a`–`z`, `0`–`9` and `-`; it never contains `"--"`; and `Slugify(got) == got`. Run `go test -race` (seeds only), then `go test -fuzz=FuzzSlugify -fuzztime=20s` from the exercise directory. If it finds something, look at the file it wrote under `testdata/fuzz/`.

---

## 6. Benchmarks and coverage

### How a benchmark runs
```go
func BenchmarkSlugify(b *testing.B) {
    for i := 0; i < b.N; i++ {
        Slugify("The Quick Brown Fox: Jumps over 13 lazy dogs!")
    }
}
```

The framework calls the function with increasing `b.N` until it runs long enough (1 s by default, `-benchtime` to change) and reports time per iteration. Benchmarks only run with `-bench`, and tests run too unless you filter them with `-run '^$'`.

Reading the output of `go test -bench=Slugify -benchmem -run '^$'`:

```
BenchmarkSlugify-8   5000000   250 ns/op   64 B/op   2 allocs/op
```

| Column | Meaning |
|---|---|
| `-8` | `GOMAXPROCS` during the run |
| `5000000` | the final `b.N` |
| `ns/op` | time per call |
| `B/op`, `allocs/op` | heap bytes and allocations per call (from `-benchmem` or `b.ReportAllocs()`) |

(The numbers above are illustrative; yours will differ.)

### Benchmark hygiene
- **Exclude setup:** do expensive setup first, then call `b.ResetTimer()` before the loop.
- **Keep the result alive:** if the compiler can prove a result is unused, it may optimise the call away. Assign it to a package-level variable (`sink = Slugify(...)`) to be safe.
- **Compare properly:** one run is noise. Run `-count=10` before and after a change and compare with the `benchstat` tool (`golang.org/x/perf/cmd/benchstat`).
- Go 1.24 added `b.Loop()` as a better loop form, and this module targets Go 1.24, so you can use it. The lesson sticks to `b.N` because most existing benchmarks you will read use it.

Allocation counts are often more useful than nanoseconds for backend code: fewer allocations means less GC work across thousands of requests. In `Slugify`, `strings.ToLower` allocates a new string whenever the input has uppercase letters, and a `strings.Builder` that grows several times allocates each time. `b.Grow(len(s))` up front avoids the regrowth.

### Coverage
```bash
go test -coverprofile=c.out ./1-beginner/003-testing-in-go/exercise/
go tool cover -func=c.out    # per-function percentages
go tool cover -html=c.out    # line-by-line view in the browser
```

- The default mode is `set` (was this line run?). With `-race` it switches to `atomic`. `-covermode=count` shows how many times.
- By default only the package under test is measured. `-coverpkg=./...` measures everything the tests touch.
- Coverage finds code **no test executes**. It says nothing about whether the assertions are any good: a test that calls `ParseOrders` and checks nothing still covers it.

Use it to find untested branches, usually error paths, not as a target number.

**Drill:** run the coverage commands above against your `exercise/` code and open the HTML view. Find an untested branch in `ParseOrders` (for example, empty input or a row with the wrong number of fields such as `"id,amount_cents\nA1\n"`), decide what it should return, and add a table-driven test using `strings.NewReader`. Then add `b.ReportAllocs()` to `BenchmarkSlugify`, note `allocs/op`, try `Grow` on your builder, and compare.

---

## Further reading
- [`testing` package docs](https://pkg.go.dev/testing)
- [Go wiki: table-driven tests](https://go.dev/wiki/TableDrivenTests)
- [Go blog: Using Subtests and Sub-benchmarks](https://go.dev/blog/subtests)
- [Go blog: Testable Examples in Go](https://go.dev/blog/examples)
- [Tutorial: Getting started with fuzzing](https://go.dev/doc/tutorial/fuzz)
- [Go Fuzzing](https://go.dev/doc/security/fuzz/)
- [Go blog: The cover story](https://go.dev/blog/cover)

Back to [the lesson](README.md).
