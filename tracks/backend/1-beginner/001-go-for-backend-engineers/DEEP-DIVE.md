# 001 · Deep dive: Go for backend engineers

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/` you can check with `go test -race`.

Contents:
1. [Errors](#1-errors)
2. [Interfaces](#2-interfaces)
3. [Structs, methods and pointers](#3-structs-methods-and-pointers)
4. [Maps and slices](#4-maps-and-slices)
5. [Mutexes and concurrency safety](#5-mutexes-and-concurrency-safety)
6. [Tooling and testing](#6-tooling-and-testing)

---

## 1. Errors

### The model
An `error` is just an interface with one method:

```go
type error interface {
    Error() string
}
```

Functions that can fail return `(result, error)` as their last value. The caller checks `err != nil` right away and either handles it or returns it with more context. There is no hidden control flow: if you can't see a `return`, the function keeps going.

### Three ways to make an error

| Kind | Example | Use when |
|---|---|---|
| Sentinel | `var ErrNotFound = errors.New("not found")` | Callers need to branch on *which* failure ("404 vs 500") |
| Wrapped | `fmt.Errorf("user %d: %w", id, ErrNotFound)` | Adding context on the way up while keeping the cause |
| Custom type | `type ValidationError struct{ Field string }` | Callers need *data* about the failure, not just its identity |

A custom type implements `Error()`:

```go
type ValidationError struct {
    Field string
}

func (e *ValidationError) Error() string {
    return "invalid " + e.Field
}
```

### Inspecting errors: `errors.Is` and `errors.As`
`%w` builds a chain. `errors.Is` walks the chain comparing *values*; `errors.As` walks it looking for a *type* and fills in your variable.

```go
err := store.Put(u)

if errors.Is(err, ErrInvalid) {           // which failure?
    // return 400
}

var ve *ValidationError
if errors.As(err, &ve) {                  // note: pointer to the target variable
    log.Printf("bad field: %s", ve.Field) // read data from the error
}
```

Never compare error strings (`err.Error() == "not found"`). The message is for humans and can change; sentinels and types are the API.

### `%w` vs `%v`
- `%w` keeps the cause reachable for `errors.Is/As`. Use it when callers may need to react to the cause.
- `%v` flattens the cause into text. Use it when you deliberately want to *hide* an implementation detail (for example, a `sql.ErrNoRows` you don't want leaking into your HTTP layer's API).

Since Go 1.20 you can wrap several causes: `fmt.Errorf("%w; %w", err1, err2)` or `errors.Join(err1, err2)`. That's useful for validating many fields at once.

### Where to handle, where to wrap
A good rule: **handle an error once.** Either log it *or* return it, never both, or the same failure shows up five times in your logs. Lower layers wrap and return; the top layer (the HTTP handler) decides the status code and logs once.

```go
// store layer: wrap with context
return User{}, fmt.Errorf("user %d: %w", id, ErrNotFound)

// handler layer: translate and log once
switch {
case errors.Is(err, ErrNotFound):
    http.Error(w, "not found", http.StatusNotFound)
case err != nil:
    log.Printf("get user: %v", err)
    http.Error(w, "internal error", http.StatusInternalServerError)
}
```

### `panic` is not an exception
`panic` is for programmer bugs and impossible states (index out of range, nil map write), not for "user not found". Don't use `panic`/`recover` as try/catch. The one common backend use of `recover` is in HTTP middleware, so one bad request doesn't crash the whole server, and `net/http` already does that for you.

### Gotcha: the typed-nil error
```go
func find() error {
    var e *ValidationError = nil
    return e            // NOT a nil error!
}
fmt.Println(find() == nil) // false
```
An interface value is nil only if both its type and its value are nil. Here the type is `*ValidationError`, so the interface isn't nil. Fix: `return nil` explicitly on success.

**Drill:** add `ErrConflict` and make `Put` return it (wrapped) when the email is already used by a *different* user ID. Write a test using `errors.Is`.

---

## 2. Interfaces

### Implicit satisfaction
A type satisfies an interface by having the methods, with no `implements` keyword. That means the *consumer* can define the interface after the fact, even for types from other packages it doesn't own.

### Keep them small, define them where they're used
The standard library's most useful interfaces have one or two methods: `io.Reader`, `io.Writer`, `fmt.Stringer`, `error`, `http.Handler`. Small interfaces are easy to fake in tests and easy to satisfy.

In a backend, the handler package declares only what it needs:

```go
// package handlers
type UserGetter interface {
    Get(id int) (User, error)
}

func NewUserHandler(users UserGetter) http.Handler { ... }
```

The handler doesn't care whether `users` is Postgres, Redis or a map. In tests you pass a fake:

```go
type fakeUsers struct{ u User; err error }
func (f fakeUsers) Get(int) (User, error) { return f.u, f.err }
```

### "Accept interfaces, return structs"
Functions should *accept* the narrowest interface they need, and constructors should *return* concrete types (`*MemoryStore`, not `UserStore`). The caller then keeps access to every method and can pick their own interface.

### The compile-time check
```go
var _ UserStore = (*MemoryStore)(nil)
```
This costs nothing at runtime, and the build fails with a clear message if `MemoryStore` drifts away from the interface. Put it next to the type.

### Type assertions and type switches
To get the concrete type back out of an interface:

```go
if s, ok := v.(fmt.Stringer); ok {   // "comma ok" form never panics
    fmt.Println(s.String())
}

switch x := v.(type) {
case int:    fmt.Println("int", x)
case string: fmt.Println("string", x)
default:     fmt.Println("something else")
}
```

The single-value form `v.(T)` panics if `v` isn't a `T`. Prefer the comma-ok form.

### `any`
`any` (alias for `interface{}`) accepts every type but tells the compiler nothing. Reach for it last. Since Go 1.18, generics usually express "works for many types" more safely.

**Drill:** write a `CountingStore` that wraps any `UserStore` and counts calls to `Get`. It should itself satisfy `UserStore`; add the compile-time check. (This "decorator" pattern is how caching and metrics layers are built.)

---

## 3. Structs, methods and pointers

### Zero values are useful
Every type has a zero value: `0`, `""`, `false`, `nil`, and for structs, all fields zeroed. Good Go types make the zero value usable. `sync.Mutex{}` and `bytes.Buffer{}` work without a constructor. Maps don't (a nil map panics on write), which is why `MemoryStore` needs `NewMemoryStore`.

### Value vs pointer receivers

| | Value receiver `func (u User) …` | Pointer receiver `func (s *MemoryStore) …` |
|---|---|---|
| Gets | a copy | the original |
| Can modify the receiver? | no (modifies the copy) | yes |
| Good for | small, immutable data (`User`, `time.Time`) | anything with a mutex, a map you mutate, or that is large |

Rule of thumb: if *any* method needs a pointer receiver, make them *all* pointer receivers for consistency.

### Method sets: why `MemoryStore{}` doesn't satisfy `UserStore`
- A value of type `T` has only the value-receiver methods.
- A `*T` has both value- and pointer-receiver methods.

Since `Get` and `Put` use `*MemoryStore`, only a `*MemoryStore` is a `UserStore`:

```go
var _ UserStore = &MemoryStore{}  // ok
var _ UserStore = MemoryStore{}   // compile error: Get has pointer receiver
```

### Constructors
Go has no constructors, just functions named `NewX` that return a ready-to-use value. Use one when the zero value isn't valid (maps to `make`, required config, validation).

### Embedding is composition, not inheritance
```go
// Not concurrency-safe as written: log needs its own lock (see section 5).
type AuditedStore struct {
    *MemoryStore          // embedded: its methods are "promoted"
    log []string
}

func (a *AuditedStore) Put(u User) error {  // overrides the promoted Put
    a.log = append(a.log, fmt.Sprintf("put %d", u.ID))
    return a.MemoryStore.Put(u)            // call the embedded one explicitly
}
```
`AuditedStore` gets `Get` for free and satisfies `UserStore`. There is no `super` or virtual dispatch: if `MemoryStore`'s methods call each other, they call `MemoryStore`'s versions, not the override.

### Exported vs unexported
Capitalized names (`User`, `Get`) are visible outside the package; lowercase (`mu`, `users`) are private to the package. That's how `MemoryStore` hides its lock and map.

**Drill:** add a value-receiver method `func (u User) Domain() string` returning the part of the email after `@`. Then try changing `Get` to a value receiver and run `go vet`. Read what it says about copying locks, then change it back.

---

## 4. Maps and slices

### Slices: a window onto an array
A slice is a small header: a pointer to an underlying array, a length and a capacity.

```go
s := make([]int, 0, 4)  // len 0, cap 4
s = append(s, 1, 2, 3)  // len 3, cap 4: same array
s = append(s, 4, 5)     // exceeds cap: Go allocates a bigger array and copies
```

Always use the result of `append`, because it may return a different array.

### The aliasing gotcha
Slicing doesn't copy. Two slices can share one array:

```go
a := []int{1, 2, 3, 4}
b := a[:2]          // b = [1 2], cap 4, shares a's array
b = append(b, 99)   // fits in cap, so it writes into a[2]
fmt.Println(a)      // [1 2 99 4]
```

When you need an independent copy, use `slices.Clone(a)` (Go 1.21+) or `append([]int(nil), a...)`.

### Pre-sizing
If you know the final size, `make([]T, 0, n)` avoids repeated re-allocation. `TopN` does this with `len(counts)`.

### nil vs empty
A `nil` slice and an empty slice both have length 0 and both work with `len`, `range` and `append`. The difference shows in JSON: `nil` encodes as `null`, `[]T{}` as `[]`. For API responses, return an empty slice if clients expect an array.

### Maps
```go
m := make(map[string]int)
m["go"]++                 // missing keys read as the zero value, so this works
v, ok := m["rust"]        // "comma ok": ok is false if the key is absent
delete(m, "go")           // safe even if the key is absent
```

Things to know:
- **Iteration order is random**, on purpose. Never rely on it. If you need order, collect the keys and sort them, as `TopN` does.
- **A nil map** can be read and ranged over, but writing to it panics.
- **Maps aren't safe for concurrent writes.** Two goroutines writing at once cause a `fatal error: concurrent map writes` that `recover` can't catch. That's why section 5 exists.
- Keys must be comparable (`==`): strings, numbers, structs of those. Slices and maps can't be keys.

### The `slices` and `maps` packages (Go 1.21+)
`TopN` could also be written with the generic helpers:

```go
slices.SortFunc(freqs, func(a, b WordFreq) int {
    return cmp.Or(
        cmp.Compare(b.Count, a.Count),   // count descending (note b, a)
        strings.Compare(a.Word, b.Word), // then word ascending
    )
})
```

`cmp.Or` (Go 1.22+) returns the first non-zero result, which is exactly "compare by A, then by B". Also handy: `slices.Contains`, `slices.Index`, `slices.Sorted(maps.Keys(m))` (Go 1.23+).

**Drill:** rewrite `TopN` with `slices.SortFunc` and `cmp.Or` and confirm the tests still pass. Then add a test that calls `TopN` twice on the same map and checks the results are identical, to prove your sort is deterministic despite random map order.

---

## 5. Mutexes and concurrency safety

### Why backends care
`net/http` runs each request in its own goroutine. Any state shared between requests (caches, in-memory stores, counters) is touched concurrently, so it needs protection.

### `Mutex` vs `RWMutex`

| | `sync.Mutex` | `sync.RWMutex` |
|---|---|---|
| Readers at once | 1 | many (`RLock`) |
| Writers at once | 1 | 1 (`Lock`), and no readers meanwhile |
| Overhead | lower | a bit higher |
| Use when | writes are common or critical sections are tiny | reads clearly dominate (e.g. a config or user cache) |

When unsure, start with `sync.Mutex`. It's simpler and often just as fast.

### Patterns
```go
s.mu.Lock()
defer s.mu.Unlock()   // unlocks on every return path, including panics
```

- **Keep critical sections short.** Validate input, format strings and do I/O *outside* the lock. `Put` validates the email before locking for this reason.
- **Never call out while holding a lock** (network calls, callbacks, other locks), or you risk slow requests and deadlocks.
- **Don't copy a struct containing a mutex.** The copy has its own independent lock, so you lose protection. `go vet` catches this.
- **Locks aren't reentrant.** Calling `Lock` twice from the same goroutine deadlocks. You also can't "upgrade" an `RLock` to a `Lock`; release it first.

### Don't leak references out of the lock
If your store held `map[int]*User` and `Get` returned the pointer, callers could modify the user *after* the lock is released, which is a race. `MemoryStore` stores and returns `User` by value, so each caller gets a copy. Keep that property when you extend it, and copy slices and maps before returning them.

### Other tools in `sync` and `sync/atomic`
- `sync.Once`: run initialization exactly once (lazy DB connection, loading config).
- `sync.WaitGroup`: wait for a group of goroutines (used in the concurrency test).
- `atomic.Int64`: a lock-free counter for metrics: `hits.Add(1)`.
- Channels: for *passing ownership* of data between goroutines. Covered in [005 · Goroutines and channels](../../2-intermediate/005-goroutines-and-channels/). A common saying: mutexes protect state, channels coordinate work.

### The race detector
`go test -race` instruments memory accesses and reports two goroutines touching the same memory without synchronization. It finds races only on code paths the tests actually run, so the concurrency test matters. It slows code roughly 2–10×, so use it in tests and CI, not in production builds.

**Drill:** remove the `RLock`/`RUnlock` from `Get` (keep `Put` locked) and run `go test -race`. Read the report: it names both goroutines and the lines involved. Put the lock back. Then add an `atomic.Int64` that counts successful `Get` calls.

---

## 6. Tooling and testing

### Everyday commands
```bash
go fmt ./...            # format; there's one style, so don't argue about it
go vet ./...            # catch suspicious code (copied locks, bad Printf args)
go test ./...           # run tests (results are cached)
go test -race ./...     # with the race detector
go test -run TopN -v ./...   # only tests matching a regex, verbose
go test -count=1 ./...  # bypass the test cache
go test -cover ./...    # coverage percentage
go mod tidy             # sync go.mod/go.sum with your imports
```

Many teams add [`staticcheck`](https://staticcheck.dev/) or [`golangci-lint`](https://golangci-lint.run/) on top of `go vet` in CI.

### Table-driven tests
The idiomatic way to test many cases is a slice of cases plus `t.Run` for a named subtest each:

```go
func TestWordCountCases(t *testing.T) {
    tests := []struct {
        name string
        in   string
        want map[string]int
    }{
        {"empty", "", map[string]int{}},
        {"punctuation only", "!?...", map[string]int{}},
        {"mixed case", "Go GO go", map[string]int{"go": 3}},
        {"unicode", "Café café", map[string]int{"café": 2}},
    }
    for _, tt := range tests {
        t.Run(tt.name, func(t *testing.T) {
            got := WordCount(tt.in)
            if !reflect.DeepEqual(got, tt.want) {
                t.Errorf("WordCount(%q) = %v, want %v", tt.in, got, tt.want)
            }
        })
    }
}
```

Run one case with `go test -run 'TestWordCountCases/unicode'`.

`t.Errorf` records a failure and keeps going; `t.Fatalf` stops this test. Use `Fatal` when continuing makes no sense (for example, setup failed).

### Test helpers and cleanup
```go
func newTestStore(t *testing.T) *MemoryStore {
    t.Helper()   // failures point at the caller's line, not this one
    s := NewMemoryStore()
    if err := s.Put(User{ID: 1, Email: "ada@example.com"}); err != nil {
        t.Fatalf("seed: %v", err)
    }
    return s
}
```
`t.Cleanup(func(){ ... })` registers teardown that runs when the test ends, which is handy for temp files and servers.

### Benchmarks
```go
func BenchmarkWordCount(b *testing.B) {
    text := strings.Repeat("the quick brown fox ", 1000)
    for i := 0; i < b.N; i++ {
        WordCount(text)
    }
}
```
Run it with `go test -bench WordCount -benchmem` to see time and allocations per call.

**Drill:** add the table-driven `TestWordCountCases` above to `exercise/basics_test.go` and get it passing (check the `unicode` case especially). Then add `BenchmarkWordCount` and compare `-benchmem` output before and after pre-sizing the map with `make(map[string]int, 64)`.

---

## Further reading
- [Effective Go](https://go.dev/doc/effective_go)
- [Go blog: Working with errors in Go 1.13](https://go.dev/blog/go1.13-errors)
- [Go blog: Go slices: usage and internals](https://go.dev/blog/slices-intro)
- [Go Code Review Comments](https://go.dev/wiki/CodeReviewComments)
- [The Go Memory Model](https://go.dev/ref/mem)
- [Go by Example](https://gobyexample.com/)

Back to [the lesson](README.md).
