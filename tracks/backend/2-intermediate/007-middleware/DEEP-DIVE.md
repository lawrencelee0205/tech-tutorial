# 007 · Deep dive: Middleware

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/` you can check with `go test -race`.

Contents:
1. [The middleware shape](#1-the-middleware-shape)
2. [Chaining and ordering](#2-chaining-and-ordering)
3. [Passing data down: context values and request IDs](#3-passing-data-down-context-values-and-request-ids)
4. [Wrapping ResponseWriter](#4-wrapping-responsewriter)
5. [Panic recovery](#5-panic-recovery)
6. [Timeouts](#6-timeouts)

---

## 1. The middleware shape

### Just functions
```go
type Middleware func(http.Handler) http.Handler
```

`http.Handler` is a one-method interface (`ServeHTTP(w, r)`), and `http.HandlerFunc` is the adapter that turns a plain function into one. A middleware takes the next handler and returns a new handler that does something before and/or after calling it.

Middleware that needs dependencies (a logger, a config value) is a function that *returns* a `Middleware`, like `Logging(logger)` and `Timeout(d)`. There are three layers of code, and they run at different times:

```go
func Logging(logger *slog.Logger) Middleware { // 1. once, when you build the stack
	return func(next http.Handler) http.Handler { // 2. once per wrapped handler
		return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			// 3. on every request, concurrently
		})
	}
}
```

Anything declared in layers 1 or 2 is **shared by all requests**. A counter or buffer there, written in layer 3, is a data race.

### Short-circuiting
A middleware may decide not to call `next` at all (auth, rate limiting, body size limits). The classic bug is forgetting to `return`:

```go
if !authorised(r) {
	http.Error(w, "forbidden", http.StatusForbidden)
	return // without this, next.ServeHTTP runs anyway
}
next.ServeHTTP(w, r)
```

### Middleware already in the standard library

| Function | Does |
|---|---|
| `http.StripPrefix(prefix, h)` | removes a path prefix before calling `h` |
| `http.TimeoutHandler(h, d, msg)` | 503 with `msg` if `h` runs longer than `d` (section 6) |
| `http.MaxBytesHandler(h, n)` (Go 1.18+) | limits request body size |
| `http.AllowQuerySemicolons(h)` (Go 1.17+) | restores `;` as a query separator |

### Global vs per-route
Wrap the whole mux for things every request needs (request ID, logging, recovery), and individual handlers for route-specific concerns:

```go
mux := http.NewServeMux()
mux.Handle("GET /orders/{id}", orders)                     // Go 1.22+ patterns
mux.Handle("POST /admin/", Chain(admin, RequireAdmin))     // only admin routes
srv := &http.Server{Handler: Chain(mux, RequestID(newID), Logging(logger), Recover(logger))}
```

(`RequireAdmin` is hypothetical here.)

**Drill:** add `func MaxBytes(n int64) Middleware` to `exercise/middleware.go` that replaces `r.Body` with `http.MaxBytesReader(w, r.Body, n)` before calling `next`. Test it with a POST built by `httptest.NewRequest("POST", "/", strings.NewReader(...))` with `n+1` bytes and a handler that calls `io.ReadAll(r.Body)`: assert the error satisfies `errors.As(err, &mbe)` for `var mbe *http.MaxBytesError` (Go 1.19+). A body of exactly `n` bytes must read fine.

---

## 2. Chaining and ordering

### How `Chain` builds the onion
`Chain(h, A, B, C)` must produce `A(B(C(h)))`, so it wraps from the *last* middleware to the first. The resulting call order is:

```
A before → B before → C before → h → C after → B after → A after
```

Code after `next.ServeHTTP` runs in reverse order. Code after `next` never runs at all if something inside panics (unless it's in a `defer`).

### A production ordering

| Order | Layer | Reason |
|---|---|---|
| 1 | Request ID | everything else can log and forward it |
| 2 | Logging / metrics | sees the final status and total duration, including recovered panics |
| 3 | Recover | turns panics from everything below into a 500 the logger can see |
| 4 | Body size limit, CORS | cheap rejections before expensive work |
| 5 | Auth | before any business logic; its 401s are still logged |
| 6 | Timeout | starts the budget right before the real work |
| 7 | Handler | |

Teams differ on details (some put rate limiting before auth, some put tracing first), but the logic is always "who needs to see what?".

### Values set inside are invisible outside
`r.WithContext(ctx)` returns a *new* request. Middleware outside keeps its own `r`, so it never sees values added by layers inside it. That's why `RequestID` must sit outside `Logging`. If an inner layer must report something up (the authenticated user ID for the access log), the outer layer puts a mutable holder in the context *before* calling `next`, and the inner layer fills it in:

```go
type logFields struct{ userID string }
type logFieldsKey struct{}

// Outer (Logging): ctx := context.WithValue(r.Context(), logFieldsKey{}, &logFields{})
// Inner (Auth):    if f, ok := r.Context().Value(logFieldsKey{}).(*logFields); ok { f.userID = id }
```

This is safe without a lock only because the same request goroutine writes and later reads it.

**Drill:** change the test middleware in `TestChainOrder` to append `name+">"` before calling `next` and `"<"+name` after it, and update the expected slice to `[]string{"a>", "b>", "handler", "<b", "<a"}`. Then do the README experiment for real: copy `TestFullStack` to `TestFullStackWrongOrder` with `Logging` and `Recover` swapped, and change its assertions to describe what actually happens (the panic log exists; the "request" log line does not).

---

## 3. Passing data down: context values and request IDs

### The key and accessor pattern
`requestIDKey` is an unexported empty struct type. No other package can construct it, so nobody can read or overwrite your value by accident, and an empty struct key allocates nothing. Only the accessor `RequestIDFrom` is exported, and it uses the comma-ok type assertion so a missing value gives `""` instead of a panic.

### `WithContext` vs `Clone`
`r.WithContext(ctx)` makes a shallow copy of the request with a new context: headers, URL and body are shared with the original. `r.Clone(ctx)` deep-copies headers and other fields. Use `WithContext` in middleware; use `Clone` only if you need to modify headers without affecting other holders of the request (for example, before forwarding to a proxy).

### Request IDs: trust and hygiene
An incoming `X-Request-ID` is user input. It ends up in every log line and in calls to other services, so:

| Risk | Defence |
|---|---|
| Huge header bloats every log line | cap the length (the exercise uses 128 bytes) |
| Newlines or control characters forge log lines | allow only a safe charset, e.g. `[A-Za-z0-9-_.]` |
| Clients pick IDs to collide with or impersonate others | trust it only when it comes from your own edge proxy; otherwise generate a new one |

Structured logging helps: `slog.NewJSONHandler` escapes values and the text handler quotes them, so injected newlines can't create fake lines. A plain `log.Printf("%s", id)` has no such protection.

To generate IDs, 16 random bytes from `crypto/rand`, hex-encoded, is plenty:

```go
func newID() string {
	b := make([]byte, 16)
	_, _ = rand.Read(b) // crypto/rand
	return hex.EncodeToString(b)
}
```

Also send the ID on outgoing requests (set the header on calls to other services) so one ID follows the request through every service's logs. That's the job tracing systems like OpenTelemetry formalise.

**Drill:** tighten `RequestID` in the exercise so an incoming ID is reused only if it is 1–128 bytes *and* every byte is a letter, digit, `-`, `_` or `.`; anything else gets `newID()`. Add cases to `TestRequestID` for `"bad\nid"` and a 129-byte ID, both of which must produce the generated `"gen-1"`, plus a valid `"abc-123"` that must be kept.

---

## 4. Wrapping ResponseWriter

### Why wrap
`http.ResponseWriter` has three methods (`Header`, `Write`, `WriteHeader`) and no getters. To learn what a handler sent, you wrap it and intercept the calls. `statusRecorder` embeds the original, so it inherits all three, and overrides only `WriteHeader`.

### Getting the details right
- **Default to 200.** A handler that only calls `Write` never calls `WriteHeader`; `net/http` sends 200 implicitly. Hence `status: http.StatusOK` at construction.
- **Record only the first status.** `net/http` ignores later `WriteHeader` calls (and logs "superfluous response.WriteHeader call"). A recorder that overwrites its field on every call can log a status the client never got. Track a `wroteHeader bool`.
- **`Write` implies `WriteHeader`.** If you track `wroteHeader`, set it in `Write` too.
- **Count bytes** by overriding `Write` and adding `n` to a counter.

```go
func (s *statusRecorder) Write(b []byte) (int, error) {
	n, err := s.ResponseWriter.Write(b)
	s.bytes += n
	return n, err
}
```

### The big pitfall: hidden optional interfaces
Real `ResponseWriter`s also implement optional interfaces, discovered by type assertion:

| Interface | Used for |
|---|---|
| `http.Flusher` | streaming: Server-Sent Events, long polling, progress output |
| `http.Hijacker` | taking over the connection (WebSockets on HTTP/1.1) |
| `io.ReaderFrom` | fast paths when copying files to the response |

Embedding promotes only the methods of the *embedded interface type* (`http.ResponseWriter`), not of the concrete value inside it. So once `Logging` wraps `w`, `w.(http.Flusher)` fails in every handler below it, and streaming silently stops working: the response is buffered until the handler returns.

### The fix: `Unwrap` and `http.ResponseController` (Go 1.20+)
Give the wrapper an `Unwrap` method, and have handlers use a `ResponseController` instead of type assertions:

```go
func (s *statusRecorder) Unwrap() http.ResponseWriter { return s.ResponseWriter }

// In a handler:
rc := http.NewResponseController(w)
if err := rc.Flush(); err != nil {
	// errors.Is(err, http.ErrNotSupported) if no layer supports flushing
}
```

`ResponseController` checks the writer for the method it needs, and if it's missing, follows `Unwrap()` down the chain. It offers `Flush`, `Hijack`, `SetReadDeadline`, `SetWriteDeadline` and (Go 1.21+) `EnableFullDuplex`.

The older alternative, adding a `Flush` method to the wrapper that type-asserts the inner writer, works but lies when the inner writer can't flush, and you need one method per optional interface.

**Drill:** add `Unwrap()` and a `bytes` counter (via a `Write` override) to your `statusRecorder`, and add a `bytes` attribute to the `Logging` log line. Write a test where a handler under `Logging` writes `"hello"` and then calls `http.NewResponseController(w).Flush()`: assert `Flush` returns `nil`, the `httptest.ResponseRecorder`'s `Flushed` field is `true`, and the log line has `bytes` equal to `5` (JSON numbers decode as `float64`). Remove `Unwrap` and watch the `Flush` assertion fail.

---

## 5. Panic recovery

### How `recover` works
`recover()` returns the panic value only when called directly from a deferred function, in the goroutine that is panicking. Otherwise it returns `nil`. So `Recover` must `defer` before calling `next`, and it protects only code running in that request's goroutine.

Since Go 1.21, `panic(nil)` panics with a `*runtime.PanicNilError`, so `recover()` returning `nil` reliably means "no panic".

### `net/http` already recovers, but badly for you
If a handler panics without your middleware, the server recovers, logs the stack to the server's `ErrorLog`, and closes the connection (HTTP/1) or resets the stream (HTTP/2). The client gets no response at all, your access log has nothing, and there is no request ID on the stack trace. Your own `Recover` turns that into a proper 500 plus a structured log line.

### `http.ErrAbortHandler`
Panicking with `http.ErrAbortHandler` is the documented way to abort a response deliberately (for example, a proxy whose upstream died mid-body). `net/http` suppresses the stack trace for it. `Recover` must re-panic it, or it would turn a deliberate abort into a 500 and an error log.

### Things recovery cannot fix
- **Headers already sent.** If the handler wrote a 200 and half a body before panicking, `http.Error` can no longer change the status; it just appends "internal server error" to the body. The client sees a corrupt 200. Ideally `Recover` skips writing when headers are already out (that needs a recorder like the one in section 4).
- **Other goroutines.** A panic in a goroutine the handler started kills the process. Give background goroutines their own `defer`/`recover`:

```go
func safeGo(logger *slog.Logger, fn func()) {
	go func() {
		defer func() {
			if v := recover(); v != nil {
				logger.Error("background panic", "panic", fmt.Sprint(v), "stack", string(debug.Stack()))
			}
		}()
		fn()
	}()
}
```

- **Fatal runtime errors.** `fatal error: concurrent map writes`, out of memory and deadlocks detected by the runtime are not panics. Nothing can recover them.

Never put the stack trace or panic value in the response body: it leaks internals. Log it, return a generic 500.

**Drill:** add a `TestRecoverReraisesAbort` modelled on `TestRecover`: the handler panics with `http.ErrAbortHandler`. Assert that the panic *does* escape `Recover` (the test's own deferred `recover()` returns exactly `http.ErrAbortHandler`) and that no `"panic recovered"` line was logged. Then add a second case where the handler calls `w.WriteHeader(http.StatusOK)` and writes `"partial"` before panicking with `"boom"`: assert what the `httptest.ResponseRecorder` actually ends up with (`Code` 200, body containing both strings), which shows why recovery after a write is only damage control.

---

## 6. Timeouts

### What the `Timeout` middleware does and doesn't do
It puts a deadline on `r.Context()`. That's all. Nothing is interrupted: the handler stops only if it, and the calls it makes, watch the context (`db.QueryContext(r.Context(), ...)`, `http.NewRequestWithContext(r.Context(), ...)`, `select` on `ctx.Done()`). A handler that loops over CPU work or calls `time.Sleep` runs to completion regardless.

When it does notice, the handler must still answer:

```go
if errors.Is(err, context.DeadlineExceeded) {
	http.Error(w, "upstream timeout", http.StatusGatewayTimeout)
	return
}
```

### The timeout tools compared

| Tool | Level | On expiry | Notes |
|---|---|---|---|
| `Timeout` middleware (context) | per request | context cancelled; handler decides the response | cooperative; keeps streaming working |
| `http.TimeoutHandler(h, d, msg)` | per handler | writes 503 with `msg`; later writes by `h` fail with `http.ErrHandlerTimeout` | buffers the response, so no `Flusher` or `Hijacker`; `h` keeps running until it returns |
| `http.Server.ReadHeaderTimeout` | per connection | connection closed | the main slowloris defence; always set it |
| `http.Server.ReadTimeout` | per connection | read fails | covers the whole body; awkward for large uploads |
| `http.Server.WriteTimeout` | per connection | writes fail; client sees a dropped connection | does not stop your handler; awkward for streaming |
| `http.Server.IdleTimeout` | per connection | idle keep-alive connection closed | |

Since Go 1.20, `http.NewResponseController(w).SetWriteDeadline(t)` (and `SetReadDeadline`) can extend or tighten these limits for a single request, for example to let one streaming endpoint run longer than the server-wide `WriteTimeout`.

### Ordering
Put `Timeout` inside `Logging` (so the log shows the full duration and the 503/504) and inside `Recover`. Remember from lesson 006 that deadlines only shrink: a `Timeout(10*time.Second)` under a load balancer that gives up after 5 s is a 5 s timeout with extra wasted work.

**Drill:** add two tests. (1) `Chain(h, Timeout(20*time.Millisecond))` where `h` does a `select` on `r.Context().Done()` and `time.After(time.Second)`, writing `504` when the context wins: assert the status is 504 and the call took well under a second. (2) The stdlib alternative: wrap a handler that waits on `<-r.Context().Done()` in `http.TimeoutHandler(h, 20*time.Millisecond, "too slow")` and assert the recorder gets `503` with body `"too slow"`. Compare: in (1) your handler chose the response; in (2) `TimeoutHandler` did.

---

## Further reading
- [`net/http`: `Handler`](https://pkg.go.dev/net/http#Handler)
- [`net/http`: `ResponseController`](https://pkg.go.dev/net/http#ResponseController)
- [`net/http`: `TimeoutHandler`](https://pkg.go.dev/net/http#TimeoutHandler)
- [`net/http`: `Server`](https://pkg.go.dev/net/http#Server)
- [Go blog: Routing enhancements for Go 1.22](https://go.dev/blog/routing-enhancements)
- [Go blog: Structured logging with slog](https://go.dev/blog/slog)
- [Go blog: Defer, panic, and recover](https://go.dev/blog/defer-panic-and-recover)
- [Go blog: Go concurrency patterns: context](https://go.dev/blog/context)

Back to [the lesson](README.md).
