# 004 · Errors and structured logging

> Track: `backend` · Level: beginner · Time: ~25 min

## Why it matters (2 min)
At 3 a.m. the only things you have are the error a client saw and your logs. Good errors tell the caller *what kind* of failure happened (so it can retry, fix its input, or give up); good logs let you find every line for one request with a single query. What to show clients, what to keep internal, and what deserves an Error-level log that pages someone are judgment calls a code generator can't make for you.

## Core concepts (8–10 min)

**Inspecting wrapped errors.** Errors get wrapped as they travel up (`fmt.Errorf("get profile: %w", err)`). Never compare with `==` or match on `err.Error()` strings; walk the chain instead:

| You have | Use | Example |
|---|---|---|
| a sentinel value | `errors.Is(err, ErrNotFound)` | "is this a not-found?" |
| a custom error *type* with data | `errors.As(err, &ve)` | "is there a `*ValidationError`, and which field?" |

```go
type ValidationError struct{ Field, Reason string }
func (e *ValidationError) Error() string { return e.Field + ": " + e.Reason }

var ve *ValidationError
if errors.As(err, &ve) { log.Println("bad field:", ve.Field) }
```

Map error kinds to HTTP status codes in **one place** at the edge, not in every handler.

**Two audiences.** Clients get a stable, safe message (`"internal error"`). Logs get the full chain (`query users: dial tcp 10.0.0.5:5432: connection refused`). Leaking internals to clients is both a security bug and an API contract you never meant to make.

**Structured logging with `log/slog`** (stdlib since Go 1.21). Key/value attributes instead of formatted strings, so log tools can filter on fields:

```go
logger := slog.New(slog.NewJSONHandler(os.Stdout, nil))
logger.Warn("request failed", "status", 400, "request_id", "req-123")
// {"time":"...","level":"WARN","msg":"request failed","status":400,"request_id":"req-123"}
```

`logger.With(attrs...)` returns a child logger that adds attributes to every line: build one per request with the request ID.

**Request IDs in `context.Context`.** Store them with `context.WithValue` using an *unexported* key type (`type ctxKey struct{}`) so no other package can collide. Only put request-scoped metadata in context, never optional function parameters.

**Levels are a contract.** Error = we are broken (alerts may fire). Warn = something odd, probably the client's fault. A 400 logged at Error level trains on-call to ignore alerts.

## Hands-on (10–15 min)
Implement the TODOs in `exercise/errlog.go`: `HTTPStatus`, `PublicMessage`, the request-ID context helpers, `LoggerFrom`, and `WriteError`, which ties them together.

```bash
cd tracks/backend
go test -race ./1-beginner/004-errors-and-structured-logging/exercise/
```

Done = `ok`. Stuck for 10+ minutes? Look at `solution/`.

## Check yourself
1. Why is `if err.Error() == "not found"` a bug waiting to happen?
2. When would you define a custom error type instead of a sentinel?
3. A validation failure is logged at Error level. What's the operational cost?

<details>
<summary>Answers</summary>

1. Any wrapping (`"user 7: not found"`) or rewording breaks the check silently. `errors.Is` follows the `%w` chain and compares identity, not text.
2. When callers need *data* from the error (which field failed, a retry-after duration, an upstream status code). A sentinel only says "what kind".
3. Error-level noise from client mistakes drowns real incidents, can trigger alerts and pages, and makes error-rate dashboards meaningless. Client errors belong at Warn (or Info) and in a 4xx metric.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (wrapped errors, two audiences, slog, request IDs in context, log levels), each with a drill
- [Go blog: Working with errors in Go 1.13](https://go.dev/blog/go1.13-errors)
- [Go blog: Structured logging with slog](https://go.dev/blog/slog)

## Next
→ [005 · Goroutines and channels](../../2-intermediate/005-goroutines-and-channels/)
