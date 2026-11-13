# 009 · Retries, timeouts and circuit breakers

> Track: `backend` · Level: advanced · Time: ~30 min

## Why it matters (2 min)
Every network call can fail, hang, or succeed slowly. Naive fixes make outages worse: unbounded retries multiply load on a struggling service (a *retry storm*), retries of non-idempotent calls double-charge customers, and missing timeouts let one slow dependency tie up every goroutine you have. Which calls are safe to retry, how much budget to spend, and when to stop calling a dependency entirely are judgment calls about your system, not library defaults.

## Core concepts (8–10 min)

**Timeouts first.** Every outbound call needs a deadline (`context.WithTimeout`, `http.Client{Timeout}`). A retry without a timeout just waits forever, twice.

**Retry only what is safe:**

| Retry? | Examples |
|---|---|
| Yes | connection refused/reset, 503, 429 (respect `Retry-After`), gRPC `Unavailable` |
| No | 400/422 validation, 401/403, 404, gRPC `InvalidArgument` |
| Only if idempotent | timeouts and 5xx on writes: the first attempt may have succeeded |

**Idempotency.** GET/PUT/DELETE are idempotent by definition; POST is not. Make writes safe to retry with an **idempotency key**: the client sends `Idempotency-Key: <uuid>`, the server stores the result per key and returns the stored result on a repeat instead of charging twice.

**Exponential backoff with full jitter.** Wait `random(0, min(max, base·2^attempt))`. Exponential growth gives the dependency room to recover; jitter spreads out clients that all failed at the same moment, so they don't retry in synchronised waves.

```
attempt:     0      1      2      3      4
cap:       100ms  200ms  400ms  800ms   1s (max)
sleep:     rand in [0, cap]
```

Also cap the *total*: a retry budget (e.g. retries ≤ 10% of requests) or a deadline over all attempts. Retry at **one** layer only: 3 retries at each of 3 layers is 27× load on the bottom service.

**Circuit breaker.** When a dependency is clearly down, stop calling it for a while: fail fast, save your own resources, and let it recover.

```
CLOSED    ── N consecutive failures ──► OPEN       (calls rejected with ErrOpen)
OPEN      ── cooldown passed ─────────► HALF-OPEN  (one trial call allowed)
HALF-OPEN ── trial succeeds ──────────► CLOSED
HALF-OPEN ── trial fails ─────────────► OPEN       (full cooldown again)
```

**Injectable time.** The breaker takes `now func() time.Time` and `Retry` takes a `Sleep` function, so tests advance a fake clock instantly instead of sleeping. Any code with timing logic should be built this way.

## Hands-on (10–15 min)
In `exercise/resilience.go`, implement `Backoff` (exponential + full jitter + cap), `Retry` (stops on success, `Permanent` errors, max attempts, or a cancelled sleep), and the `Breaker` state machine (`NewBreaker`, `State`, `Allow`, `Record`).

```bash
cd tracks/backend
go test -race ./3-advanced/009-retries-timeouts-circuit-breakers/exercise/
```

Done = `ok`. The tests take milliseconds because nothing really sleeps. Stuck for 10+ minutes? Look at `solution/`.

## Check yourself
1. A payment POST times out after 5 s. Is it safe to retry? What would make it safe?
2. Why add jitter if exponential backoff already spreads retries out?
3. Why does the half-open state let exactly *one* call through instead of all of them?

<details>
<summary>Answers</summary>

1. Not by default: the timeout says nothing about whether the charge happened, so a retry may charge twice. It becomes safe with an idempotency key that the payment service deduplicates on (Stripe's API works this way).
2. Without jitter, all clients that failed together retry together at 100 ms, 200 ms, 400 ms...: synchronised spikes that can knock the recovering service over again. Jitter turns the spikes into a smooth spread.
3. The dependency may still be broken. One probe tests it at almost no cost; letting all traffic through at once is a thundering herd that can push a barely recovered service straight back down.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (timeouts, safe retries, idempotency, backoff with jitter, retry budgets, circuit breakers and bulkheads, injectable time), each with a drill
- [AWS Architecture Blog: Exponential backoff and jitter](https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/)
- [Google SRE book: Handling overload](https://sre.google/sre-book/handling-overload/) and [Addressing cascading failures](https://sre.google/sre-book/addressing-cascading-failures/)
- [Stripe: Idempotent requests](https://docs.stripe.com/api/idempotent_requests)
- [`sony/gobreaker`](https://github.com/sony/gobreaker), a widely used Go circuit breaker

## Next
→ [010 · Profiling with pprof](../010-profiling-with-pprof/)
