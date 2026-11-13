# 011 · Deep dive: Distributed tracing with OpenTelemetry

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/` you can check with `go test -race`. The exercise stays stdlib-only; the OpenTelemetry steps in section 6 are clearly marked optional.

Contents:
1. [Traces and spans](#1-traces-and-spans)
2. [Span context](#2-span-context)
3. [The W3C `traceparent` header](#3-the-w3c-traceparent-header)
4. [Propagation: extract and inject](#4-propagation-extract-and-inject)
5. [Sampling](#5-sampling)
6. [OpenTelemetry](#6-opentelemetry)

---

## 1. Traces and spans

### What a span really holds
The exercise only moves IDs around. A real span, as a tracing backend stores it, has more:

| Field | Example | Purpose |
|---|---|---|
| trace ID | `4bf92f35…` | groups all spans of one request |
| span ID | `00f067aa0ba902b7` | identifies this span |
| parent span ID | the caller's span ID, or empty for the root | builds the tree |
| name | `GET /orders/{id}` | what kind of work; low cardinality (section 5) |
| kind | server, client, producer, consumer, internal | how to draw and connect it |
| start / end time | timestamps | duration and position on the timeline |
| attributes | `http.response.status_code=500` | searchable details |
| events | "retrying", with a timestamp | point-in-time notes inside the span |
| status | unset / ok / error | for error highlighting and error-based sampling |

Spans are **sent separately** by each service, often out of order, and the backend reassembles the tree from the parent IDs. No service ever holds the whole trace. That's why a single service that forgets to propagate breaks the tree: the downstream spans arrive with a parent nobody knows, or in a different trace altogether.

### Client and server spans
An outgoing call usually produces two spans: a **client** span in the caller (time including the network) and a **server** span in the callee (time inside the service). The gap between them is network time, queueing, or a proxy. If a 300 ms client span wraps a 20 ms server span, the problem isn't in the callee's code.

### Spans across async work
For a message queue, the producer creates a **producer** span and puts the context in the message headers; the consumer creates a **consumer** span whose parent is that context. When one consumer span handles a batch of messages from many traces, a single parent doesn't fit; OpenTelemetry uses **span links** (references to other span contexts) for that.

### What to make a span
A span per network call, DB query and significant internal step is plenty. A span per loop iteration or tiny function makes traces unreadable and expensive. Use attributes and events for detail inside a span.

**Drill:** the exercise has no notion of a finished span. In `exercise/tracing.go`, add:

```go
type Span struct {
    SpanContext
    Parent     SpanID // zero for a root span
    Name       string
    Start, End time.Time
}
```

and a `Recorder` with a `sync.Mutex` and a `[]Span`, with `Record(Span)` and `Spans() []Span` (return a copy). Write `StartSpan(ctx context.Context, ids IDGenerator, name string) (context.Context, *Span)` on top of `StartChild`, setting `Parent` from the span already in `ctx`. In a test, start a root span, then start two children in two goroutines (using `RandomIDs{}`, see section 2's gotcha), record all three, and check both children have `Parent == root.SpanID` and the root's `TraceID`. Run `go test -race`.

---

## 2. Span context

### Why it's so small
Only the trace ID, the current span ID, the flags (and optionally `tracestate`, section 3) cross a process boundary. Everything else in a span stays local and is exported separately. That keeps the header tiny, so it costs almost nothing to send on every request.

### Riding in `context.Context`
Inside a process, the current span lives in the `context.Context`:

- `context.WithValue` returns a **new** context; the parent is unchanged. So a child span replaces the "current span" only for code that receives the new context.
- Lookups walk up the chain of parents, so values are cheap to add but not meant to hold lots of data.
- The key type `spanKey struct{}` is unexported. No other package can construct the same key, so nobody can overwrite or read your value by accident. Never use a string like `"span"` as a key: any package could collide with it (linters such as staticcheck flag built-in key types).
- `SpanContext` is stored by **value**, so nothing can mutate it after the fact. That makes it safe to share between goroutines.

### Gotchas
- **Forgetting to pass `ctx`.** A function that calls `context.Background()` (or `context.TODO()`) instead of using the request's context silently starts a new trace. Search your code for `context.Background()` in request paths.
- **Goroutines need the context too.** `go process(ctx, job)` keeps the trace; `go process(job)` doesn't. If the background work must outlive the request, `context.WithoutCancel(ctx)` (Go 1.21+) keeps the values (the span) but drops the cancellation.
- **Test helpers that aren't concurrency-safe.** `seqIDs` in the tests does `s.n++` with no lock, which is fine in sequential tests but a data race if two goroutines start spans with it. Use `RandomIDs{}` in concurrent tests, or add a mutex.

### The trace ID belongs in your logs
The point of a trace ID is to jump between signals: from an error log line to the trace, and back. Add it to every log line written during the request (lesson 004's structured logging). With `log/slog`, one way is to pass the context (`logger.InfoContext(ctx, ...)`) and wrap the handler so its `Handle(ctx, r)` method adds a `trace_id` attribute from `SpanFromContext(ctx)`.

**Drill:** add `func TraceIDFromContext(ctx context.Context) string` to `exercise/tracing.go`: the 32-char lowercase hex trace ID of the current span, or `""` when there is none. Test both cases, plus a case where a `SpanContext` was stored with `context.WithValue(ctx, "span", sc)` (a string key), which must return `""` because it isn't under `spanKey{}`. A linter would flag the string key in your test; that's the point, so add a comment saying so. Run `go test -race`.

---

## 3. The W3C `traceparent` header

### Field by field

```
00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01
```

| Field | Size | Rules |
|---|---|---|
| version | 2 hex | `00` today; `ff` is always invalid |
| trace-id | 32 hex (16 bytes) | lowercase; all zeros is invalid |
| parent-id | 16 hex (8 bytes) | the **sender's** span ID; all zeros is invalid |
| trace-flags | 2 hex (8 bits) | bit 0 = sampled; other bits must be ignored if unknown |

The exercise accepts only version `00`, which is a safe simplification. The spec asks parsers to be forward-compatible: for a *higher* version, try to parse the first 55 characters as version `00` and ignore anything after them (as long as it's separated by `-`). Newer revisions of the spec (Trace Context Level 2) define bit 1 of the flags as a "random" flag, which says the trace ID was generated randomly. That's exactly why the rule is "ignore unknown bits", and why the test expects flags `03` to mean "sampled".

### Validate strictly, fail softly
Strict parsing (exact length, lowercase hex, separators) protects you from garbage and injection. But the *reaction* to an invalid header is to start a new trace, never to fail the request. The spec also says: if `traceparent` is invalid, drop `tracestate` too.

### `tracestate`: the vendor side-channel
```
tracestate: congo=t61rcWkgMzE,rojo=00f067aa0ba902b7
```
A comma-separated list of `key=value` entries (at most 32) where tracing vendors keep their own data. Rules of thumb: pass it along unchanged if you don't understand it; a vendor that updates its own entry moves it to the front.

### Header mechanics in Go
HTTP header names are case-insensitive. `http.Header` stores them in canonical form (`Traceparent`), and `Get`/`Set` canonicalize the name you pass, so `h.Get("traceparent")` works. Only direct map access (`h["traceparent"]`) would miss it.

### Other formats you'll meet
Before W3C Trace Context, every system had its own header: Zipkin's B3 (`X-B3-TraceId` and friends, or a single `b3` header), Jaeger's `uber-trace-id`, AWS X-Ray's `X-Amzn-Trace-Id`. A fleet where some services speak B3 and others W3C has broken traces at every boundary between them. OpenTelemetry lets you configure several propagators at once while migrating.

**Drill:** add a fuzz test to `exercise/tracing_test.go`:

```go
func FuzzParseTraceparent(f *testing.F) {
    f.Add(example)
    f.Add("")
    f.Add(strings.ToUpper(example))
    f.Fuzz(func(t *testing.T, s string) {
        sc, err := ParseTraceparent(s)
        if err != nil {
            return
        }
        // Property: whatever we accept, we can format and parse back to the same value.
        again, err := ParseTraceparent(sc.Traceparent())
        if err != nil || again != sc {
            t.Fatalf("round trip of %q: got %+v, %v; want %+v", s, again, err, sc)
        }
    })
}
```

Plain `go test -race` runs the seed inputs only. To actually fuzz, run `go test -run=^$ -fuzz=FuzzParseTraceparent -fuzztime=30s ./3-advanced/011-distributed-tracing-with-otel/exercise/`. If it finds a failing input, it saves it under `testdata/fuzz/`, and from then on plain `go test` replays it.

---

## 4. Propagation: extract and inject

### The loop
```
[service A]                                   [service B]
ctx has span A ─► Inject(ctx, req.Header) ─► Middleware: Parse(header) = parent
                  traceparent: 00-T-A-01      StartChild ─► ctx has span B (trace T, parent A)
```

Every boundary needs both halves: an **extractor** on the way in (`Middleware`) and an **injector** on the way out (`Inject`). The same idea applies to gRPC (metadata), message queues (message headers), and even background jobs stored in a database (save the `traceparent` string with the job).

### Inject belongs in the transport, not in every call site
Calling `Inject` manually before every `http.Client` call works until someone forgets once. Put it in an `http.RoundTripper` so every request made with that client is covered. One rule matters: a `RoundTripper` **must not modify the request it's given**. Clone it first:

```go
type Transport struct {
    Base http.RoundTripper // nil means http.DefaultTransport
}

func (t Transport) RoundTrip(req *http.Request) (*http.Response, error) {
    base := t.Base
    if base == nil {
        base = http.DefaultTransport
    }
    req = req.Clone(req.Context()) // copies headers, so the caller's request is untouched
    Inject(req.Context(), req.Header)
    return base.RoundTrip(req)
}
```

The context reaches the transport only if the caller builds the request with it: `http.NewRequestWithContext(ctx, ...)`. `http.Get(url)` uses `context.Background()` and loses the trace.

### Fan-out across goroutines
Calling three services in parallel from one handler: pass the same request `ctx` to each goroutine. Each outgoing call becomes its own child (in real tracing each gets its own client span), all sharing the trace ID. Because the span context is an immutable value in an immutable context, this needs no locking.

### Where propagation breaks in practice
- A proxy, gateway or service mesh sidecar that strips unknown headers.
- A service that uses a different propagation format (section 3).
- Async hops: a queue where nobody copies the header into the message.
- Code paths that create a fresh `context.Background()` (section 2).
- **Untrusted input.** At your public edge, the client controls `traceparent`. A malicious client could force every request to be sampled (cost) or attach requests to someone else's trace ID. Many teams start a fresh trace at the edge, or at least ignore the incoming sampled flag there.

**Drill:** add the `Transport` above to `exercise/tracing.go`. Test it end to end: start `httptest.NewServer(Middleware(&seqIDs{}, handler))` whose handler sends the span it sees on a buffered channel; then build a request with `http.NewRequestWithContext` whose context carries a span from `StartChild(context.Background(), RandomIDs{})`, send it with `&http.Client{Transport: Transport{}}`, and check the server's span has your trace ID but a different span ID. Also check that the original request's `Header` has no `traceparent` (proof that you cloned). Run `go test -race`.

---

## 5. Sampling

### Head sampling
The decision is made once, at the root, and travels in the sampled flag. Downstream services honour it, which is what `StartChild` does by copying `Sampled` from the parent. Two important details:

- **Unsampled requests still propagate.** A request with flags `00` must still carry `traceparent` downstream. If a service drops it for unsampled requests, the next service sees no parent and (like `StartChild` does) starts a *new, sampled* root, producing orphan fragments.
- **Ratio decisions should depend on the trace ID**, not on a fresh random number in each service. Then every service that makes its own decision for the same trace makes the same one. OpenTelemetry's `TraceIDRatioBased` sampler works this way, and its `ParentBased` wrapper makes a service follow the parent's flag whenever there is one.

Unsampled spans aren't free, but they're cheap: no attributes are recorded and nothing is exported, yet the context still flows.

### Tail sampling
Decide *after* the trace is complete: keep every trace with an error or with latency above a threshold, plus a small percentage of the rest. This is what you usually want, but it needs every span of a trace in one place. In the OpenTelemetry Collector that means a `tail_sampling` processor, and when you run several collectors, routing spans by trace ID (a load-balancing exporter) so a trace isn't split across instances. The collector also has to buffer spans while it waits for a trace to finish, which costs memory.

Common setup: services sample 100% (or a high ratio) at the head and export to collectors, which tail-sample down to what you can afford to store.

### Cardinality and cost
| Thing | Cardinality rule | Why |
|---|---|---|
| span **name** | low: `GET /users/{id}`, not `GET /users/42` | backends group and aggregate by name; per-ID names make every span unique |
| span **attributes** | high is OK (`user.id`, `order.id`) | they're for searching one trace |
| metrics derived from spans | low only | each attribute combination becomes a time series |

Also mind what goes into attributes: no passwords, tokens, or full request bodies; be careful with personal data, since trace backends are often widely readable inside a company. SDKs cap attributes per span (OpenTelemetry's default limit is 128) and drop the rest.

**Drill:** add `func SampledByRatio(id TraceID, ratio float64) bool` to `exercise/tracing.go`: read the last 8 bytes of the ID as a big-endian `uint64` (`encoding/binary`) and compare it against `ratio` scaled to the `uint64` range. Handle `ratio <= 0` (never) and `ratio >= 1` (always) explicitly, because converting `1.0 * math.MaxUint64` back to `uint64` overflows. Test that the same ID always gives the same answer, and that out of 10000 `RandomIDs{}.NewTraceID()` values at ratio 0.1, between 800 and 1200 are sampled. Run `go test -race`.

---

## 6. OpenTelemetry

### How the exercise maps to the real thing

| Exercise | OpenTelemetry Go |
|---|---|
| `SpanContext` | `trace.SpanContext` (also tracks whether it's remote) |
| `ContextWithSpan` / `SpanFromContext` | `trace.ContextWithSpan` / `trace.SpanFromContext` |
| `StartChild` | `tracer.Start(ctx, "name")`, which returns `(ctx, span)` |
| `ParseTraceparent` + `Inject` | `propagation.TraceContext{}` with `propagation.HeaderCarrier` |
| `Middleware` | `otelhttp.NewHandler` |
| `Transport` (section 4 drill) | `otelhttp.NewTransport` |
| `IDGenerator` / `RandomIDs` | `sdktrace.WithIDGenerator` / the SDK's default random generator |

### API vs SDK
OpenTelemetry splits into the **API** (`go.opentelemetry.io/otel`, `.../otel/trace`), which libraries call, and the **SDK** (`go.opentelemetry.io/otel/sdk/trace`), which only `main` configures: sampler, exporter, batching. Without an SDK the API is a no-op, so a library can be instrumented without forcing tracing on its users.

Using the API in application code:

```go
import (
    "context"

    "go.opentelemetry.io/otel"
    "go.opentelemetry.io/otel/attribute"
    "go.opentelemetry.io/otel/codes"
)

var tracer = otel.Tracer("techtutorial/orders")

func chargeCard(ctx context.Context, orderID string) error {
    ctx, span := tracer.Start(ctx, "chargeCard")
    defer span.End() // a span that never ends is never exported
    span.SetAttributes(attribute.String("order.id", orderID))

    if err := callPayments(ctx); err != nil { // pass ctx on: the next span is a child
        span.RecordError(err)
        span.SetStatus(codes.Error, "charge failed")
        return err
    }
    return nil
}
```

### Setup gotchas
- **The default global propagator does nothing.** Unless `main` calls `otel.SetTextMapPropagator(propagation.TraceContext{})` (or a composite with `propagation.Baggage{}`), nothing is extracted or injected and every service starts its own traces. This is the most common "traces are disconnected" bug.
- **Flush on shutdown.** The batching exporter buffers spans. Call `tp.Shutdown(ctx)` on the tracer provider before exiting, after the HTTP server has drained (lesson 012), or the last spans are lost.
- **Set a service name.** Without one, spans show up as `unknown_service`. The `OTEL_SERVICE_NAME` environment variable is the easiest way.
- **Configuration by environment.** The OTLP exporters read standard variables such as `OTEL_EXPORTER_OTLP_ENDPOINT`, which lets the same binary export to a local Jaeger or a vendor.
- **Baggage is not trace context.** The `baggage` header carries arbitrary key-values to every downstream service, including third parties you call. Never put secrets or personal data in it.

### The pipeline
```
service (SDK) ──OTLP──► OpenTelemetry Collector ──► Jaeger / Tempo / vendor
                         (batching, tail sampling,
                          attribute scrubbing, routing)
```
Sending to a Collector instead of directly to a vendor keeps vendor choice, sampling and scrubbing out of your code.

**Drill:** first, stdlib-only: real propagators carry `tracestate` along with `traceparent`. Add a `TraceState string` field to `SpanContext`; in `Middleware`, when the `traceparent` is valid, copy the incoming `tracestate` header into the parent; in `StartChild`, copy it from parent to child; in `Inject`, set the `tracestate` header when it's non-empty. Extend `TestPropagationAcrossServices` so service A's incoming request carries `tracestate: congo=t61rcWkgMzE` and service B sees the same value, and add a case proving an invalid `traceparent` drops it. Run `go test -race`.

*Optional, needs module downloads, do it outside this repo:* in a scratch module, wrap a `http.ServeMux` with `otelhttp.NewHandler`, set the TraceContext propagator, and export with `go.opentelemetry.io/otel/exporters/stdout/stdouttrace` to see real spans printed as JSON. Then point the OTLP HTTP exporter at the Jaeger container from the lesson.

---

## Further reading
- [W3C Trace Context spec](https://www.w3.org/TR/trace-context/)
- [W3C Baggage spec](https://www.w3.org/TR/baggage/)
- [OpenTelemetry: traces concepts](https://opentelemetry.io/docs/concepts/signals/traces/)
- [OpenTelemetry: context propagation](https://opentelemetry.io/docs/concepts/context-propagation/)
- [OpenTelemetry: sampling](https://opentelemetry.io/docs/concepts/sampling/)
- [OpenTelemetry Go getting started](https://opentelemetry.io/docs/languages/go/getting-started/)
- [`go.opentelemetry.io/otel`](https://pkg.go.dev/go.opentelemetry.io/otel) and [`otelhttp`](https://pkg.go.dev/go.opentelemetry.io/contrib/instrumentation/net/http/otelhttp)
- [Go fuzzing](https://go.dev/doc/security/fuzz/)

Back to [the lesson](README.md).
