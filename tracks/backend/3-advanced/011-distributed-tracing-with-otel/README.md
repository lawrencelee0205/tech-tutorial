# 011 · Distributed tracing with OpenTelemetry

> Track: `backend` · Level: advanced · Time: ~30 min

## Why it matters (2 min)
One user request can touch a gateway, five services, a queue and two databases. When it's slow, logs from each service tell you *that* something was slow; a trace tells you *which hop* and *why*, on one timeline. Tracing only works if context is propagated across every boundary: one service that drops the header splits every trace in two. Deciding what to trace, what to sample, and where propagation must not break is design work.

## Core concepts (8–10 min)

**Trace and span.** A *trace* is the whole request. A *span* is one unit of work in it (an HTTP handler, a DB query, an outgoing call) with a start, an end, attributes, and a parent:

```
trace 4bf92f35...                               time ─►
├─ GET /checkout            (gateway)    [================================]
│  ├─ POST /orders          (orders)       [=======================]
│  │  ├─ INSERT orders      (postgres)        [===]
│  │  └─ POST /charge       (payments)              [==============]   ◄ the slow hop
│  └─ GET /recommendations  (recs)                                   [==]
```

**Span context** is the small part that crosses process boundaries: trace ID (16 bytes), span ID (8 bytes) and a *sampled* flag. Within a process it rides in `context.Context`; between processes it rides in a header.

**W3C `traceparent`**, the standard header (OpenTelemetry's default propagator):

```
traceparent: 00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01
             ││ └──────────── trace-id ────────┘ └── parent-id ─┘ └┴ flags (bit 0 = sampled)
             └┴ version
```

**Propagation = extract + inject.** On the way in, middleware *extracts* the header and starts a child span; on the way out, the client *injects* the current span into the outgoing request. The service receiving the call sees your span as its parent.

**Sampling.** Tracing every request is expensive. *Head sampling* decides at the root and propagates the decision in the flags, so a trace is either complete or absent; downstream services must respect it. *Tail sampling* (in the OTel Collector) keeps traces after the fact, e.g. all errors and slow ones.

**OpenTelemetry (OTel)** is the vendor-neutral standard: one API and SDK for traces, metrics and logs, exporting via OTLP to Jaeger, Tempo, Honeycomb, Datadog, and so on. In real Go code you'd use `go.opentelemetry.io/otel` and the `otelhttp` middleware, which do what you build here plus timing, attributes and export. Put the trace ID in your log lines too (lesson 004), so you can jump from a log line to its trace.

## Hands-on (10–15 min)
Implement the propagation core with the stdlib only, in `exercise/tracing.go`: `ParseTraceparent` / `Traceparent` (strict W3C validation), the context helpers, `StartChild`, the server `Middleware` (extract), and `Inject` for outgoing calls. `TestPropagationAcrossServices` checks that service A and service B end up in the same trace.

```bash
cd tracks/backend
go test -race ./3-advanced/011-distributed-tracing-with-otel/exercise/
```

Done = `ok`. Stuck for 10+ minutes? Look at `solution/`.

Real-world next step (needs module downloads): wrap a server with `otelhttp.NewHandler`, an `http.Client` with `otelhttp.NewTransport`, and export to a local Jaeger (`docker run -p 16686:16686 -p 4318:4318 jaegertracing/all-in-one`).

## Check yourself
1. An incoming `traceparent` is malformed. Why start a new trace instead of returning 400?
2. Why does the middleware create a *new* span ID instead of reusing the incoming one?
3. Service B samples 10% of traces on its own, ignoring the incoming flag. What do your traces look like?

<details>
<summary>Answers</summary>

1. Tracing is observability, not business logic: it must never make requests fail. A bad header (old client, buggy proxy) costs you a trace link, not an outage. The spec says to ignore an invalid `traceparent` and restart the trace.
2. The incoming parent-id identifies the *caller's* span. Each service's work is its own span, and the parent-child link (our span's parent = their span ID) is what builds the tree. Reusing the ID would merge two spans and break the timeline.
3. Broken traces: for 90% of the sampled requests, B's spans are missing, so traces have holes exactly where you may need them. Respect the upstream decision (head sampling), or make the decision in one place: the root or a tail-sampling collector.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (traces and spans, span context, traceparent, propagation, sampling, OpenTelemetry), each with a drill
- [W3C Trace Context spec](https://www.w3.org/TR/trace-context/)
- [OpenTelemetry: traces concepts](https://opentelemetry.io/docs/concepts/signals/traces/)
- [OpenTelemetry Go getting started](https://opentelemetry.io/docs/languages/go/getting-started/)

## Next
→ [012 · Graceful shutdown and deploys](../012-graceful-shutdown-and-deploys/)
