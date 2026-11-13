# 007 · Middleware

> Track: `backend` · Level: intermediate · Time: ~25 min

## Why it matters (2 min)
Every endpoint needs the same things: a request ID, an access log, panic recovery, a timeout, often auth and metrics. Writing them once as middleware keeps handlers about business logic and makes the behaviour uniform. The subtle part is *order*: put recovery outside logging and your 500s vanish from the logs; put the request ID inside logging and your logs can't be correlated. Getting the stack right is a design review question, not a typing exercise.

## Core concepts (8–10 min)

**The shape.** In Go a middleware is just a function from handler to handler:

```go
type Middleware func(http.Handler) http.Handler

func Logging(logger *slog.Logger) Middleware {
    return func(next http.Handler) http.Handler {
        return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
            start := time.Now()          // before
            next.ServeHTTP(w, r)
            logger.Info("request", "path", r.URL.Path, "duration", time.Since(start)) // after
        })
    }
}
```

**Chaining = onion.** `Chain(h, A, B, C)` builds `A(B(C(h)))`; requests go in through A and out through A.

```
request ─► RequestID ─► Logging ─► Recover ─► Timeout ─► handler
response ◄─────────────────────────────────────────────────┘
```

| Layer | Why it sits there |
|---|---|
| RequestID first | everything after it (logs, panics, downstream calls) can read the ID |
| Logging outside Recover | Recover turns the panic into a 500, *then* Logging records that 500 |
| Recover outside Timeout and the handler | catches panics from everything inside it |

**Passing data down:** `r.WithContext(context.WithValue(...))`. Passing data *up* (like the status code) needs a wrapper around `http.ResponseWriter`. Watch out: a wrapper hides optional interfaces like `http.Flusher`. Use `http.NewResponseController(w)` or implement `Unwrap() http.ResponseWriter` when you need them.

**Gotchas:**
- Trust an incoming `X-Request-ID` only from your own edge/proxy, and bound its length (it goes into every log line).
- `recover()` only works in the goroutine that panicked. A panic in a goroutine your handler starts still kills the process.
- A context timeout only helps if handlers pass `r.Context()` to DB and HTTP calls. `http.TimeoutHandler` additionally writes a 503 for you; `http.Server{ReadHeaderTimeout, WriteTimeout}` protect at the connection level.

## Hands-on (10–15 min)
Implement `Chain`, `RequestID`/`RequestIDFrom`, `Logging` (with a status-recording `ResponseWriter` wrapper), `Recover` and `Timeout` in `exercise/middleware.go`. `TestFullStack` checks they work together.

```bash
cd tracks/backend
go test -race ./2-intermediate/007-middleware/exercise/
```

Done = `ok`. Stuck for 10+ minutes? Look at `solution/`. Then try swapping `Logging` and `Recover` in `TestFullStack` and predict what breaks before you run it.

## Check yourself
1. With `Chain(h, Recover, Logging)`, a handler panics. What does the access log show?
2. Why does `Logging` need its own `ResponseWriter` wrapper?
3. Your handler starts `go sendEmail()` and that goroutine panics. Does `Recover` save you?

<details>
<summary>Answers</summary>

1. Nothing for that request. The panic unwinds straight through `Logging` (its "after" code never runs) and is caught outside it, so the failed request is invisible in the access log, the one place you'd look.
2. `http.ResponseWriter` has no getter for the status code. Wrapping it and overriding `WriteHeader` is the only way to observe what the handler wrote (same for bytes written).
3. No. `recover` only catches panics in its own goroutine, and an unrecovered panic in any goroutine crashes the whole process. Background goroutines need their own `defer recover()`, or better, use a job queue.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (the middleware shape, chaining and ordering, context values and request IDs, wrapping ResponseWriter, panic recovery, timeouts), each with a drill
- [`net/http` Handler docs](https://pkg.go.dev/net/http#Handler)
- [`http.ResponseController`](https://pkg.go.dev/net/http#ResponseController)
- [Alex Edwards: Making and using middleware](https://www.alexedwards.net/blog/making-and-using-middleware)

## Next
→ [008 · gRPC basics](../008-grpc-basics/)
