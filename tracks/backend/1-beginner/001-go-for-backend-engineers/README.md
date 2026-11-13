# 001 · Go for backend engineers

> Track: `backend` · Level: beginner · Time: ~30 min

## Why it matters (2 min)
Go powers much of the cloud-native world (Kubernetes, Docker, Terraform, Prometheus), so reading it is a core infra skill. More importantly, it makes things that other languages hide explicit: errors are values, concurrency is built in, and interfaces are small. Those habits make you better at designing backends in any language.

## Core concepts (8–10 min)
What's *different* from Java, C#, Python or Node:

**Errors are return values, not exceptions.**

```go
u, err := store.Get(id)
if err != nil {
    return fmt.Errorf("loading user: %w", err)   // %w wraps: adds context, keeps the cause
}
```

Check a wrapped cause with `errors.Is(err, ErrNotFound)`. *Sentinel errors* (`var ErrNotFound = errors.New("not found")`) are the Go version of typed exceptions.

**Interfaces are implicit.** No `implements` keyword. Any type with the right methods satisfies the interface. Define interfaces where they're *used* (in the handler package), keep them small, and swap a fake in for tests.

```go
type UserStore interface {
    Get(id int) (User, error)
}
var _ UserStore = (*MemoryStore)(nil)   // compile-time check that MemoryStore satisfies it
```

**Structs, methods, pointers.** `func (s *MemoryStore) Put(u User)` uses a *pointer receiver*: the method can modify `s`, and `s` isn't copied. Use pointer receivers for anything that holds a mutex or a map.

**Maps and slices.** `make(map[string]int)`, `append(slice, x)`. A `nil` map can be read but **panics on write**, so always `make` it.

**Mutexes.** HTTP handlers run concurrently, so shared state needs a lock. `sync.RWMutex` allows many readers or one writer: `RLock` for `Get`, `Lock` for `Put`, and `defer` the unlock.

**Tooling is built in.** `go test`, `go vet`, `go fmt`, and `go test -race` to detect data races.

## Hands-on (10–15 min)
Complete `exercise/basics.go`:

1. `WordCount`: case-insensitive word counts.
2. `TopN`: sorted top words (count desc, word asc).
3. `MemoryStore`: a concurrency-safe `UserStore` that returns *wrapped* sentinel errors.

```bash
cd tracks/backend
go test -race ./1-beginner/001-go-for-backend-engineers/exercise/
```

Done = `ok`. Then compare with `solution/`.

## Check yourself
1. Why `fmt.Errorf("user %d: %w", id, ErrNotFound)` instead of just returning `ErrNotFound`?
2. What happens if you remove the mutex and run `go test -race`?
3. Why does `MemoryStore` use pointer receivers?

<details>
<summary>Answers</summary>

1. Context ("which user?") for logs, while `errors.Is` still finds the cause. Returning the bare sentinel loses the context; using `%v` instead of `%w` loses the cause.
2. The race detector reports a data race on the map (and concurrent map writes can crash the program with a fatal error).
3. A value receiver would copy the struct, mutex included. Copying a mutex breaks it (`go vet` warns), and writes would go to the copy.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (errors, interfaces, structs and pointers, maps and slices, mutexes, tooling), each with a drill
- [A Tour of Go](https://go.dev/tour/)
- [Effective Go: errors](https://go.dev/doc/effective_go#errors)

## Next
→ [002 · HTTP server and JSON API](../002-http-server-and-json-api/)
