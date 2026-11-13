# 002 · Deep dive: HTTP server and JSON API

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/` you can check with `go test -race`.

Contents:
1. [Handlers and routing](#1-handlers-and-routing)
2. [JSON in and out](#2-json-in-and-out)
3. [Status codes](#3-status-codes)
4. [API contract details](#4-api-contract-details)
5. [Testing handlers](#5-testing-handlers)
6. [Running the server: timeouts and shutdown](#6-running-the-server-timeouts-and-shutdown)

---

## 1. Handlers and routing

### The one interface everything is built on
```go
type Handler interface {
    ServeHTTP(ResponseWriter, *Request)
}
```

A `*http.ServeMux` is itself a `Handler`: its `ServeHTTP` picks another handler by pattern and calls it. That's why `NewServer` can return `mux` as an `http.Handler`, and why tests can call `h.ServeHTTP(rec, req)` without a network.

`http.HandlerFunc` is an adapter type that turns a plain function into a `Handler`:

```go
type HandlerFunc func(ResponseWriter, *Request)

func (f HandlerFunc) ServeHTTP(w ResponseWriter, r *Request) { f(w, r) }
```

`mux.HandleFunc(pattern, fn)` is shorthand for `mux.Handle(pattern, http.HandlerFunc(fn))`.

### Go 1.22 patterns
The pattern syntax is `[METHOD ][HOST]/[PATH]`. This module says `go 1.23` in `go.mod`, so the new behaviour is on. (Modules declaring an older `go` version, or `GODEBUG=httpmuxgo121=1`, get the old mux.)

| Pattern | Matches | Doesn't match |
|---|---|---|
| `GET /todos` | `GET /todos`, and also `HEAD /todos` | `/todos/`, `POST /todos` |
| `GET /todos/{id}` | `/todos/1`, `/todos/abc` | `/todos/1/extra`, `/todos/` |
| `/files/{path...}` | `/files/a/b/c` (`path` = `a/b/c`) | |
| `/todos/` | anything starting with `/todos/` (a subtree) | |
| `/todos/{$}` | exactly `/todos/` | `/todos/1` |

Things worth knowing:
- A wildcard matches **one whole path segment**. `{id}` never spans a `/`; only the final `{name...}` form does.
- `r.PathValue("id")` returns `""` if the pattern has no wildcard called `id`. It never errors, so a typo in the name shows up as "every request is a 400".
- A `GET` pattern also serves `HEAD`.
- If the path matches some pattern but no pattern has this method, the mux replies **405** and sets an `Allow` header listing the methods that would work.

### Precedence: most specific wins
When two patterns match, the more specific one wins, regardless of registration order:

```go
mux.HandleFunc("GET /todos/{id}", getTodo)
mux.HandleFunc("GET /todos/latest", getLatest) // wins for /todos/latest
```

If neither pattern is more specific than the other, registering the second one **panics** at startup:

```go
mux.HandleFunc("GET /posts/{id}", a)  // more specific method
mux.HandleFunc("/posts/latest", b)    // more specific path: conflict, panics
```

Panicking at startup is a feature: you find the ambiguity in the first test run, not in production.

### Middleware is just a function
A middleware takes a handler and returns a handler that does something before or after calling it:

```go
func withCacheControl(next http.Handler) http.Handler {
    return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
        w.Header().Set("Cache-Control", "no-store") // before
        next.ServeHTTP(w, r)
        // after: next has already written the response
    })
}
```

Wrap the whole mux (`return withCacheControl(mux)`) and it runs for every request, including the mux's own 404 and 405 replies. Logging, request IDs (lesson 004), auth and panic recovery are all built this way.

### Gotcha: forgetting `return`
```go
if err != nil {
    writeError(w, http.StatusBadRequest, "invalid JSON")
    // missing return!
}
writeJSON(w, http.StatusCreated, todo)
```
This writes two JSON bodies back to back, and the second `WriteHeader` is ignored (the server logs `http: superfluous response.WriteHeader call`). The client sees a 400 status with a body that isn't valid JSON. Every `writeError` in a handler should be followed by `return`.

### Concurrency
The server runs each request on its own goroutine. Closures registered in `NewServer` all capture the same `store`, which is why `Store` holds a `sync.Mutex`. Anything else you capture (a counter, a cache map) needs the same care.

**Drill:** write `withCacheControl` (above) in `exercise/server.go` and make `NewServer` return `withCacheControl(mux)`. Add a test that checks the header on `GET /todos` *and* on `PUT /todos` (the mux's own 405 reply), proving the middleware wraps the mux rather than individual routes.

---

## 2. JSON in and out

### Decoding: `Decoder` vs `Unmarshal`
`json.NewDecoder(r.Body).Decode(&v)` reads from a stream. `json.Unmarshal(data, &v)` needs the whole body in memory first. For request bodies, the `Decoder` is the usual choice. Two things it does **not** do by default:

1. Reject unknown fields. `{"titel": "x"}` decodes fine into `struct{ Title string }` and leaves `Title` empty.
2. Reject trailing data. `{"title":"a"}{"title":"b"}` decodes the first object and ignores the rest.

A stricter decode:

```go
dec := json.NewDecoder(r.Body)
dec.DisallowUnknownFields()
if err := dec.Decode(&in); err != nil {
    // 400
}
if err := dec.Decode(&struct{}{}); err != io.EOF {
    // 400: body must contain a single JSON object
}
```

### Which error did I get?

| Body | Error from `Decode` |
|---|---|
| empty | `io.EOF` |
| `{"title":` (cut off) | `io.ErrUnexpectedEOF` |
| `not json` | `*json.SyntaxError` |
| `{"title": 5}` | `*json.UnmarshalTypeError` |
| unknown field (with `DisallowUnknownFields`) | a plain error: `json: unknown field "titel"` |
| bigger than the `MaxBytesReader` limit | `*http.MaxBytesError` (Go 1.19+) |

Use `errors.As` to tell them apart if you want friendlier messages. All of them are the client's fault, so all of them are 4xx.

### Struct tags and matching
```go
type Todo struct {
    ID    int    `json:"id"`
    Title string `json:"title"`
    Done  bool   `json:"done"`
    notes string // unexported: never encoded or decoded
}
```

- Without a tag the key is the Go field name (`"Title"`).
- Decoding matches keys **case-insensitively**, preferring an exact match. `{"TITLE": "x"}` fills `Title`.
- `json:"-"` skips a field; `json:"done,omitempty"` drops it when it holds the zero value.
- Unexported fields are silently ignored. A struct with only lowercase fields encodes as `{}`, and no error tells you why.

### Missing vs zero
After decoding `{}` into `struct{ Done bool }`, `Done` is `false`, exactly the same as after decoding `{"done": false}`. When you need to know whether the client sent the field (PATCH requests), use a pointer:

```go
var in struct {
    Done *bool `json:"done"`
}
// in.Done == nil means "not sent"
```

### Encoding details
- `Encoder.Encode` writes a trailing newline. That's why the tests use `strings.TrimSpace` before comparing to `"[]"`.
- Map keys are sorted, struct fields come out in declaration order.
- By default `<`, `>` and `&` in strings are escaped as `<` and so on, which is safe for HTML. `enc.SetEscapeHTML(false)` turns it off.
- `[]byte` encodes as a base64 string; `time.Time` as RFC 3339.
- JavaScript numbers lose precision above 2^53. If IDs might get that big, send them as strings (the `,string` tag option does this for numbers).

### Gotcha: errors after the status is sent
`writeJSON` calls `WriteHeader(status)` and *then* encodes. If encoding fails halfway (say, a value that can't be encoded, like a channel), the status has already gone out, so the client gets a 200 with half a body. For values you control this rarely matters. When it does, encode into a `bytes.Buffer` first and only write the status once encoding succeeded.

**Drill:** add two rows to the body list in `TestCreateValidation`: `{"title": "a", "titel": "b"}` (unknown field) and `{"title": "a"}{"title": "b"}` (trailing data). Make your `POST /todos` handler reject both with 400 using `DisallowUnknownFields` and the second `Decode`.

---

## 3. Status codes

### Beyond the lesson's table

| Code | Meaning | Typical backend use |
|---|---|---|
| 200 OK | success with a body | reads, updates that return the resource |
| 201 Created | resource created | POST; return it and a `Location` header |
| 202 Accepted | queued, not done yet | async jobs; return a job ID to poll |
| 204 No Content | success, no body | DELETE, or PUT when you don't echo the resource |
| 400 Bad Request | input is malformed or invalid | bad JSON, failed validation |
| 401 Unauthorized | *who are you?* | missing or invalid credentials |
| 403 Forbidden | *I know who you are, and no* | authenticated but not allowed |
| 404 Not Found | no such resource | also used to hide resources the caller may not see |
| 405 Method Not Allowed | wrong verb for this path | the mux does this for you |
| 409 Conflict | clashes with current state | duplicate email, version mismatch |
| 413 Content Too Large | body too big | `MaxBytesReader` tripped |
| 415 Unsupported Media Type | wrong `Content-Type` | XML sent to a JSON API |
| 422 Unprocessable Content | well-formed but semantically invalid | some APIs use this instead of 400 for validation |
| 429 Too Many Requests | rate limited | add `Retry-After` |
| 500 Internal Server Error | our bug | never for bad input |
| 502 / 503 / 504 | upstream broken / we're overloaded / upstream timed out | dependency failures |

400 vs 422 is a style choice. Pick one and use it everywhere.

### Check in the right order
A handler usually validates in this order, and the order decides the status:

1. Parse the path (`strconv.Atoi` fails) → **400**
2. Parse the body → **400**
3. Look the resource up → **404**
4. Check business rules against current state → **409**
5. Do the work → **200 / 201 / 204**

`GET /todos/abc` is a 400, not a 404: the request is malformed, so there's nothing to look up.

### Retries depend on the code
Clients, load balancers and SDKs often retry on 5xx and 429 and never retry other 4xx. So:
- Returning 500 for bad input makes clients retry a request that can never succeed.
- Returning 400 for a database outage makes clients give up on a request that would succeed in a second.

### Idempotency
`GET`, `PUT` and `DELETE` are meant to be idempotent: sending the same request twice leaves the server in the same state as sending it once. `POST` isn't: two identical `POST /todos` create two todos. That's why clients retry `DELETE` freely but need care (or an idempotency key) with `POST`.

The second `DELETE /todos/1` returning 404 (as `TestDelete` expects) is still idempotent: the *state* is the same, only the response differs. Some APIs return 204 both times. Either is fine if documented.

### 204 means no body
A 204 or 304 response must not have a body. The real server refuses: `Write` returns `http.ErrBodyNotAllowed`. Don't rely on `httptest.ResponseRecorder` to catch this for you; `TestDelete` checks `rec.Body.Len() != 0` explicitly.

**Drill:** add `func (s *Store) SetDone(id int, done bool) (Todo, bool)` and a `PATCH /todos/{id}` route that takes `{"done": true}`. Return 200 with the updated todo; 400 for a non-numeric id, bad JSON, or a missing `done` (decode into a `*bool`); 404 if the todo doesn't exist. Cover each code with a table-driven test that uses the `do` helper.

---

## 4. API contract details

### `null` vs `[]` (and `{}`)
A `nil` slice **and** a `nil` map both encode as `null`. `Store.List` already does `make([]Todo, 0, len(s.todos))`, so `GET /todos` returns `[]`. Keep that property whenever you add a list-returning endpoint, including nested slices inside structs.

### One error shape everywhere
`writeError` always produces `{"error": "..."}`. Clients can then write one error-handling path. Some teams use a richer shape; RFC 9457 ("problem details") is a standard one:

```json
{"type": "https://example.com/errors/validation", "title": "title is required", "status": 400}
```

Whatever you pick, two gotchas:
- The mux's built-in 404 and 405 replies are **plain text**, not your JSON shape. If that matters, wrap the mux in a middleware or register explicit handlers.
- Don't fix that by registering a catch-all `"/"` route. `"/"` matches every path with every method, so `PUT /todos` would hit it instead of getting a 405 (`TestWrongMethod` would fail).

### Limit the body
```go
r.Body = http.MaxBytesReader(w, r.Body, 1<<20) // 1 MiB
```

Without this, a client can stream gigabytes into your decoder. Once the limit is hit, further reads return a `*http.MaxBytesError` and the server knows to close the connection afterwards. You can detect it and return a more precise status:

```go
var tooBig *http.MaxBytesError
if errors.As(err, &tooBig) {
    writeError(w, http.StatusRequestEntityTooLarge, "body too large")
    return
}
```

(`http.StatusRequestEntityTooLarge` is 413.)

### Small things clients notice
- **`Location` on 201.** `w.Header().Set("Location", "/todos/"+strconv.Itoa(t.ID))` before writing tells clients where the new resource lives.
- **`Content-Type` on every JSON response**, including errors. `writeJSON` handles this; a hand-written `w.Write` doesn't.
- **Validate after trimming.** `"   "` is an empty title. `TestCreateValidation` checks it.
- **Field names are forever.** Renaming `done` to `completed` breaks every deployed client. Add new fields freely; remove or rename only with a new version.
- **`omitempty` on a bool hides `false`.** `{"id":1,"title":"x"}` with no `done` forces clients to treat "missing" as false. For a field clients always read, don't use `omitempty`.

**Drill:** wrap `r.Body` with `http.MaxBytesReader(w, r.Body, 1<<20)` in your `POST /todos` handler and return 413 with the usual `{"error": ...}` shape when it trips. Test it with ``do(t, h, "POST", "/todos", `{"title": "`+strings.Repeat("a", 2<<20)+`"}`)`` and check both the status and that the response body decodes as JSON.

---

## 5. Testing handlers

### What the `httptest` pieces do
- `httptest.NewRequest(method, target, body)` builds a server-side `*http.Request` (as a handler would receive it). It panics on bad input, which is fine in tests. `body` can be `nil`.
- `httptest.NewRecorder()` is a `ResponseWriter` that records everything: `rec.Code` (defaults to 200 if the handler never calls `WriteHeader`), `rec.Body` (a `*bytes.Buffer`) and `rec.Header()`.
- `rec.Result()` returns an `*http.Response`, handy when you want to test with the same code you'd use against a real server.

### Test through the mux, not the closure
The `do` helper calls `NewServer(...).ServeHTTP`, so each test exercises routing, method matching and `PathValue` as well as the handler logic. If you instead call a handler function directly, the mux never ran, so `r.PathValue("id")` returns `""`. In that case set it yourself (Go 1.22+):

```go
req := httptest.NewRequest("GET", "/todos/1", nil)
req.SetPathValue("id", "1")
getTodo(rec, req)
```

Testing through the mux is usually the better default: it tests what clients actually hit.

### Assert on the contract, not on bytes
Comparing whole response strings (`{"id":1,"title":"x","done":false}\n`) breaks when you add a field. Decode into a struct or `map[string]any` and check the fields you care about, as `TestCreateGetList` does with `json.Unmarshal`. The exception is something that *is* the contract, like `[]` vs `null`.

### Real network tests
`httptest.NewServer` starts a real server on a loopback port:

```go
srv := httptest.NewServer(NewServer(NewStore()))
defer srv.Close()

resp, err := srv.Client().Get(srv.URL + "/todos")
if err != nil {
    t.Fatal(err)
}
defer resp.Body.Close()
```

It's slower than the recorder but tests things the recorder can't: real headers on the wire, `Content-Length`, connection handling, client timeouts. It's also the standard way to fake a *third-party* HTTP API your code calls.

### Race detection needs concurrency
`go test -race` only reports races on code that actually runs concurrently. The existing tests make requests one at a time, so they'd pass even if `Store` had no mutex. A test that fires requests in parallel is what gives `-race` something to find.

**Drill:** add `TestConcurrentCreates`: start 50 goroutines that each POST a todo through one `NewServer(NewStore())` (use a `sync.WaitGroup`), then `GET /todos` and check there are exactly 50 todos with 50 distinct IDs. Run it with `go test -race`. Then temporarily comment out the `Lock`/`Unlock` in `Store.Create`, rerun, and read the race report.

---

## 6. Running the server: timeouts and shutdown

The README's bonus uses `http.ListenAndServe(":8080", handler)`. That's fine for trying things out, but it builds an `http.Server` with **no timeouts**: a client that opens a connection and sends headers one byte a minute ties up a goroutine and a file descriptor forever. Enough of them and the server stops accepting work.

### The four timeouts

| Field | Limits | Typical value |
|---|---|---|
| `ReadHeaderTimeout` | time to read the request headers | 2–5 s |
| `ReadTimeout` | time to read headers **and** body | 5–30 s |
| `WriteTimeout` | from end of header read until the response is written | longer than your slowest handler |
| `IdleTimeout` | how long a keep-alive connection waits for the next request | 60–120 s |

`ReadHeaderTimeout` is the one you should never skip. `WriteTimeout` doesn't stop your handler; it only makes its writes fail. To actually bound handler time, use `http.TimeoutHandler` (which replies 503) or pass a deadline through `r.Context()` to your database calls.

### Graceful shutdown
When the process gets SIGTERM (a deploy, a scale-down), you want to stop accepting new connections and let in-flight requests finish:

```go
package main

import (
    "context"
    "errors"
    "log"
    "net/http"
    "os"
    "os/signal"
    "syscall"
    "time"
)

func main() {
    srv := &http.Server{
        Addr:              ":8080",
        Handler:           http.NotFoundHandler(), // your NewServer(NewStore()) here
        ReadHeaderTimeout: 5 * time.Second,
        ReadTimeout:       10 * time.Second,
        WriteTimeout:      15 * time.Second,
        IdleTimeout:       60 * time.Second,
    }

    ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
    defer stop()

    go func() {
        if err := srv.ListenAndServe(); err != nil && !errors.Is(err, http.ErrServerClosed) {
            log.Fatal(err)
        }
    }()

    <-ctx.Done() // wait for Ctrl+C or SIGTERM

    shutdownCtx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
    defer cancel()
    if err := srv.Shutdown(shutdownCtx); err != nil {
        log.Printf("shutdown: %v", err)
    }
}
```

Key facts:
- `ListenAndServe` returns `http.ErrServerClosed` as soon as `Shutdown` is called. That's the normal case, not a failure.
- `Shutdown` closes the listeners, then waits for active requests to finish or for its context to expire, whichever comes first.
- Kubernetes and most orchestrators send SIGTERM, wait a grace period (30 s by default in Kubernetes), then SIGKILL. Keep your shutdown timeout below that.

**Drill:** add `func NewHTTPServer(addr string, h http.Handler) *http.Server` to `exercise/server.go`, setting all four timeouts. Write a test that checks `ReadHeaderTimeout > 0` on the result, then an end-to-end test using `httptest.NewServer(NewServer(NewStore()))`: ``srv.Client().Post(srv.URL+"/todos", "application/json", strings.NewReader(`{"title":"e2e"}`))`` should return 201 and `Content-Type: application/json`.

---

## Further reading
- [Go blog: Routing enhancements for Go 1.22](https://go.dev/blog/routing-enhancements)
- [`net/http` package docs](https://pkg.go.dev/net/http) (read the `ServeMux` section for the full pattern rules)
- [`net/http/httptest` package docs](https://pkg.go.dev/net/http/httptest)
- [Go blog: JSON and Go](https://go.dev/blog/json)
- [`encoding/json` package docs](https://pkg.go.dev/encoding/json)
- [Writing Web Applications](https://go.dev/doc/articles/wiki/)

Back to [the lesson](README.md).
