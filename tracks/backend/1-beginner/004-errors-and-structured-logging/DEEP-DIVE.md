# 004 · Deep dive: Errors and structured logging

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/` you can check with `go test -race`.

Contents:
1. [Inspecting wrapped errors](#1-inspecting-wrapped-errors)
2. [Two audiences: clients and logs](#2-two-audiences-clients-and-logs)
3. [Structured logging with log/slog](#3-structured-logging-with-logslog)
4. [Request IDs in context.Context](#4-request-ids-in-contextcontext)
5. [Log levels are a contract](#5-log-levels-are-a-contract)

---

## 1. Inspecting wrapped errors

### What "the chain" really is
`fmt.Errorf("get profile: %w", err)` returns an error with an `Unwrap() error` method that gives back `err`. `errors.Is` and `errors.As` call `Unwrap` repeatedly and test each error along the way:

```
"get profile: user 7: not found"
   └─ Unwrap → "user 7: not found"
                 └─ Unwrap → ErrNotFound   ← errors.Is(err, ErrNotFound) stops here: true
```

Since Go 1.20 an error can also have `Unwrap() []error`, which turns the chain into a tree. `errors.Join(a, b)` and `fmt.Errorf("%w and %w", a, b)` both produce one. `Is` and `As` search it depth-first.

### `errors.As` needs the right target type
The target must be a non-nil **pointer** to a type that implements `error` (or to an interface type). `ValidationError` has a pointer-receiver `Error` method, so the type that implements `error` is `*ValidationError`, and the target is a `**ValidationError`:

```go
var ve *ValidationError
errors.As(err, &ve)    // correct

var bad ValidationError
errors.As(err, &bad)   // panics at run time: ValidationError doesn't implement error
errors.As(err, ve)     // panics: ve is a nil *ValidationError, not a pointer to ve
```

`go vet` catches both mistakes, and `go test` runs that check automatically.

You can also match on behaviour instead of a concrete type, using an interface target:

```go
var timeout interface{ Timeout() bool }
if errors.As(err, &timeout) && timeout.Timeout() {
    // retryable
}
```

### Custom `Is` methods
A type can say "I count as that sentinel" by defining `Is(target error) bool`:

```go
var ErrInvalid = errors.New("invalid input")

func (e *ValidationError) Is(target error) bool { return target == ErrInvalid }
```

Now `errors.Is(err, ErrInvalid)` is true for every wrapped `*ValidationError`, and callers who only care about the category don't need `errors.As`.

### Order matters in a classifier
`HTTPStatus` checks cases top to bottom. With a joined error that contains both a `*ValidationError` and `ErrNotFound`, whichever case comes first wins. That's a deliberate decision, so make it explicit with a test row rather than leaving it to chance.

### Wrapping style
- Add what *this* function was doing, not what failed below: `get profile: user 7: not found` reads as a path from the top to the root cause.
- Lowercase, no trailing punctuation, no "failed to" or "error:" prefixes. They pile up: `error: failed to get profile: error: failed to...`.
- Wrap with `%w` inside your own code. At a boundary where you don't want callers to depend on a dependency's errors (a `*pq.Error`, say), translate it into your own sentinel or use `%v`.

**Drill:** add `var ErrConflict = errors.New("conflict")` to `exercise/errlog.go` and map it to 409 and the public message `"conflict"` in `HTTPStatus` and `PublicMessage`. Add two rows to `TestHTTPStatusAndPublicMessage`: a wrapped `ErrConflict`, and `errors.Join(&ValidationError{Field: "email", Reason: "taken"}, ErrConflict)`. Decide which status the joined error should get, write that in the row, and make the code agree.

---

## 2. Two audiences: clients and logs

### Same failure, two messages

| | Client response | Log line |
|---|---|---|
| Who reads it | other programs, end users, attackers | you, on-call, your log search |
| Goal | tell the caller what *they* can do | tell you what *happened* |
| Content | stable, safe, documented | full error chain, IDs, timings |
| Changes | breaking change for clients | change freely |

`HTTPStatus` and `PublicMessage` are the one place that translates between the two. Handlers never invent status codes or messages for errors; they return errors and call `WriteError`.

### 4xx and 5xx get different treatment
- **4xx:** the client can fix it, so be specific. `"email: must contain @"` is a good public message, which is why `PublicMessage` returns `ve.Error()` for a `*ValidationError`.
- **5xx:** the client can't fix it, and the details help attackers. `"internal error"` is all they get. Everything else goes in the log.

### What leaks, in practice
- Hostnames and IPs (`dial tcp 10.0.0.5:5432`), which map your network.
- SQL fragments and table names from database errors.
- File paths and stack traces, which reveal your layout and library versions.
- Raw `encoding/json` errors, which mention Go type and field names.
- User input echoed back unescaped. `encoding/json` escapes `<`, `>` and `&` by default, which helps, but plain-text responses don't.

A sneaky one: building a `ValidationError` from a lower-level error, as in `&ValidationError{Field: "file", Reason: err.Error()}`. The `Reason` is public, so anything inside `err` now is too.

### Let clients point at your logs
A generic message is safe but hard to support: "I got an internal error" gives you nothing to search for. Returning the request ID (section 4) in the response, as a header or a field, lets a client quote it, and you can find every log line for that request with one query. The ID reveals nothing about your internals.

**Drill:** make `WriteError` add `"request_id"` to the JSON body when `RequestID(ctx)` isn't empty. In `TestWriteErrorInternal`, assert that `body["request_id"] == "req-123"` and that the body still doesn't contain `10.0.0.5`. Check that `TestWriteErrorValidationIsWarn` (no request ID in its context) still passes and its body has no `request_id` key.

---

## 3. Structured logging with log/slog

### The pieces (Go 1.21+)

| Type | Role |
|---|---|
| `*slog.Logger` | what you call: `Info`, `Warn`, `With`, `LogAttrs` |
| `slog.Handler` | interface that formats and writes records |
| `slog.NewJSONHandler`, `slog.NewTextHandler` | built-in handlers (JSON, or `key=value`) |
| `slog.Record` | one log event: time, level, message, attributes |
| `slog.Attr` | one key/value pair |
| `slog.Value` | the value half, with kinds for string, int, time, duration, group, any |

### Two ways to pass attributes
```go
logger.Warn("request failed", "status", 400, "request_id", id)   // alternating key, value

logger.LogAttrs(ctx, slog.LevelWarn, "request failed",           // typed Attrs
    slog.Int("status", 400),
    slog.String("request_id", id),
)
```

The alternating form is convenient but loose: a missing value produces a `!BADKEY` attribute in your output. `go vet` (Go 1.21+) checks the alternating pairs for you. `LogAttrs` with typed constructors can't get out of step and avoids some allocations, so it's a good default in hot paths.

### `With`, groups and the cost of building attributes
- `logger.With(attrs...)` returns a child logger that adds those attributes to every record. The built-in handlers format them once, up front, so it's cheaper than repeating them on every call.
- `slog.Group("http", slog.Int("status", 400), slog.String("method", "GET"))` nests attributes: `{"http":{"status":400,"method":"GET"}}` in JSON.
- The built-in handlers don't remove duplicate keys. Calling `With("request_id", ...)` twice gives two `request_id` keys.
- Arguments are evaluated even when the level is disabled. For expensive values, check `logger.Enabled(ctx, slog.LevelDebug)` first or use a `LogValuer` (below).

### Handler options
```go
logger := slog.New(slog.NewJSONHandler(os.Stdout, &slog.HandlerOptions{
    Level:     slog.LevelInfo, // minimum level; Info if nil
    AddSource: true,           // adds "source": file and line
    ReplaceAttr: func(groups []string, a slog.Attr) slog.Attr {
        if a.Key == slog.TimeKey && len(groups) == 0 {
            return slog.Attr{} // an empty Attr is dropped
        }
        return a
    },
}))
```

Dropping the time attribute like this makes log output deterministic, which is handy in tests and golden files. `ReplaceAttr` is also where teams rename keys to match their log platform.

### Redaction with `LogValuer`
A type can control how it's logged by implementing `LogValue() slog.Value`. The built-in handlers resolve it before writing:

```go
type Secret string

func (Secret) LogValue() slog.Value { return slog.StringValue("REDACTED") }

logger.Info("login", "token", Secret("abc123")) // ..."token":"REDACTED"
```

This puts the safety on the *type*, so nobody has to remember to redact at each call site.

### The default logger
`slog.SetDefault(logger)` makes the top-level functions (`slog.Info`, ...) use your logger, and also routes the old `log` package's output (`log.Printf`) through it. Libraries should accept a `*slog.Logger` rather than use the default, so the application decides where logs go.

### Testing logs
The tests in this lesson log JSON into a `bytes.Buffer` and decode it into `map[string]any`. Remember that JSON numbers decode as `float64`, which is why the check is `"status": float64(500)`. If you write your own `slog.Handler`, the `testing/slogtest` package (Go 1.21+) checks it against the rules every handler should follow.

**Drill:** add the `Secret` type above to `exercise/errlog.go`. Write a test that logs `slog.Any("token", Secret("abc123"))` through `LoggerFrom(WithRequestID(context.Background(), "req-1"), base)` and uses the `decodeLog` helper to assert that `token` is `"REDACTED"`, `request_id` is `"req-1"`, and the raw buffer doesn't contain `abc123`.

---

## 4. Request IDs in context.Context

### How `context.WithValue` works
A context is an immutable linked list. `context.WithValue(parent, key, val)` returns a new node pointing at `parent`; `ctx.Value(key)` walks up the list comparing keys with `==` until it finds a match or reaches the root. So:
- The original `ctx` is unchanged. You must use the returned one.
- Lookups are linear in the depth of the chain. That's fine for a handful of values.
- A missing key returns `nil`, which is why `RequestID` uses a comma-ok type assertion.

### Why an unexported struct key
```go
type ctxKey struct{}
```

Two packages that both used the string `"request_id"` as a key would silently overwrite each other. A key of an unexported type can only be created inside this package, so no other code can collide with it, even by accident. Linters flag built-in types like `string` used as keys for this reason. An empty struct also costs nothing to allocate.

Exposing `WithRequestID` and `RequestID` instead of the key keeps the type safe too: callers can't store an `int` under your key.

### What belongs in context
Good: request-scoped metadata that crosses API boundaries. Request ID, trace span, authenticated user, deadline.

Bad: anything a function needs to do its job. A database handle, a config value or an optional parameter hidden in context makes dependencies invisible and turns a compile error into a runtime `nil`. Pass those as arguments or struct fields.

### Getting the ID into the context: middleware
```go
func withRequestID(next http.Handler) http.Handler {
    return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
        id := r.Header.Get("X-Request-ID")
        if id == "" || len(id) > 64 {
            id = newRequestID()
        }
        w.Header().Set("X-Request-ID", id)
        next.ServeHTTP(w, r.WithContext(WithRequestID(r.Context(), id)))
    })
}

func newRequestID() string {
    b := make([]byte, 8)
    _, _ = rand.Read(b) // crypto/rand
    return hex.EncodeToString(b)
}
```

Notes:
- `r.WithContext` returns a shallow copy of the request with the new context. The original `r` is unchanged.
- Accepting an incoming ID lets a request be traced across services, but it's client input: cap its length (and, ideally, its character set) so nobody stuffs megabytes or fake log lines into your logs.
- Put this middleware outermost, so every log line, including the ones from other middleware, has the ID.

### An alternative: a context-aware handler
`LoggerFrom(ctx, base)` asks every handler to fetch a request logger. Another approach is a `slog.Handler` wrapper that reads the ID from the context passed to `InfoContext`, `LogAttrs` and friends:

```go
type ctxHandler struct{ slog.Handler }

func (h ctxHandler) Handle(ctx context.Context, r slog.Record) error {
    if id := RequestID(ctx); id != "" {
        r.AddAttrs(slog.String("request_id", id))
    }
    return h.Handler.Handle(ctx, r)
}

func (h ctxHandler) WithAttrs(as []slog.Attr) slog.Handler {
    return ctxHandler{h.Handler.WithAttrs(as)}
}

func (h ctxHandler) WithGroup(name string) slog.Handler {
    return ctxHandler{h.Handler.WithGroup(name)}
}
```

The gotcha is in the last two methods: without them, the embedded handler's `WithAttrs` returns an *unwrapped* handler, so any logger built with `.With(...)` silently stops adding the ID. Also note the built-in handlers ignore the context completely; only a wrapper like this uses it.

### Gotcha: work that outlives the request
`r.Context()` is cancelled when the client disconnects or the handler returns. A goroutine you start from a handler with that context (sending an email, writing an audit record) gets cancelled with it. `context.WithoutCancel(ctx)` (Go 1.21+) keeps the values, including the request ID, but drops the cancellation.

**Drill:** add `func RequestIDMiddleware(next http.Handler) http.Handler` to `exercise/errlog.go`, based on `withRequestID` above. Test it with `httptest.NewRecorder` and an inner `http.HandlerFunc` that records `RequestID(r.Context())`: with an incoming `X-Request-ID: abc` the inner handler sees `abc`; without one it sees a non-empty generated ID; in both cases the response's `X-Request-ID` header matches what the inner handler saw.

---

## 5. Log levels are a contract

### What each level promises

| Level | `slog` value | Means | Who acts |
|---|---|---|---|
| Debug | `LevelDebug` (-4) | detail for developers; usually off in production | nobody, unless investigating |
| Info | `LevelInfo` (0) | normal, notable events: started, config loaded, job finished | nobody |
| Warn | `LevelWarn` (4) | unexpected but handled: bad client input, a retry that succeeded | look at trends |
| Error | `LevelError` (8) | we failed to do our job: a 5xx, a lost message | someone, possibly now |

The gaps between values are deliberate: you can define custom levels in between (`slog.Level(2)`) if you really need one.

### Why misused levels cost money
Alerts are usually rules on log level or on error-rate metrics. If client mistakes log at Error:
- error dashboards spike every time a client misbehaves;
- on-call gets paged for problems they can't fix;
- people learn to ignore Error, and the real incident hides in the noise.

The reverse is just as bad: a database outage logged at Info never alerts anyone.

### Log once, at the edge
Lower layers wrap and return; `WriteError` logs once with the final status. Logging at every layer produces five lines for one failure, each with less context than the last. (This is the "handle an error once" rule from lesson 001, applied to logs.)

### Cases that look like errors but aren't yours
- **`context.Canceled`:** the client went away (closed the tab, timed out on its side). Nothing is broken on your side, and nobody is waiting for the response. Info or Warn, not Error.
- **404 on a lookup:** normal traffic. Info or Warn, depending on whether it's interesting.
- **`context.DeadlineExceeded` from a dependency:** *is* your problem (a 504 here), but it's often a symptom of the dependency. One Error line per request can turn one upstream outage into thousands of pages; alert on the rate instead.

### Changing the level at run time
```go
var level slog.LevelVar // zero value is Info
logger := slog.New(slog.NewJSONHandler(os.Stdout, &slog.HandlerOptions{Level: &level}))

level.Set(slog.LevelDebug) // e.g. from an admin endpoint, without a restart
```

`*slog.LevelVar` is safe to change while other goroutines log.

**Drill:** make `WriteError` log at Info when `errors.Is(err, context.Canceled)`, whatever status `HTTPStatus` returns. Add a test like `TestWriteErrorValidationIsWarn` that passes `fmt.Errorf("query users: %w", context.Canceled)` and asserts `entry["level"] == "INFO"`, and confirm `TestWriteErrorInternal` still sees `ERROR`.

---

## Further reading
- [Go blog: Working with errors in Go 1.13](https://go.dev/blog/go1.13-errors)
- [`errors` package docs](https://pkg.go.dev/errors)
- [Go blog: Structured logging with slog](https://go.dev/blog/slog)
- [`log/slog` package docs](https://pkg.go.dev/log/slog)
- [`testing/slogtest` package docs](https://pkg.go.dev/testing/slogtest)
- [Go blog: Go Concurrency Patterns: Context](https://go.dev/blog/context)
- [`context` package docs](https://pkg.go.dev/context)

Back to [the lesson](README.md).
