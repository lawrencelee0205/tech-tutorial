# 009 · Deep dive: Retries, timeouts and circuit breakers

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/` you can check with `go test -race`.

Contents:
1. [Timeouts and deadline budgets](#1-timeouts-and-deadline-budgets)
2. [What is safe to retry](#2-what-is-safe-to-retry)
3. [Idempotency keys](#3-idempotency-keys)
4. [Exponential backoff with jitter](#4-exponential-backoff-with-jitter)
5. [Retry budgets and retry storms](#5-retry-budgets-and-retry-storms)
6. [Circuit breakers and bulkheads](#6-circuit-breakers-and-bulkheads)
7. [Injectable time](#7-injectable-time)

---

## 1. Timeouts and deadline budgets

### Why timeouts come first
A call without a timeout can hold a goroutine, a connection and some memory forever. Under load, a slow dependency then exhausts *your* resources, and you fail even for requests that never touch it. Retries, breakers and everything else in this lesson assume calls end in bounded time.

### The layers of `net/http` timeouts
The zero `http.Client` (and `http.DefaultClient`) has **no timeout**. Set one, and tune the transport for the phases you care about:

```go
func newClient() *http.Client {
	t := http.DefaultTransport.(*http.Transport).Clone() // keeps proxy settings and HTTP/2
	t.TLSHandshakeTimeout = 2 * time.Second
	t.ResponseHeaderTimeout = 2 * time.Second // after the request is sent, until headers arrive
	t.MaxIdleConnsPerHost = 32                // the default of 2 causes connection churn under load
	return &http.Client{
		Transport: t,
		Timeout:   5 * time.Second, // the whole exchange, including reading the body
	}
}
```

Cloning `http.DefaultTransport` matters: a bare `&http.Transport{}` silently drops `ProxyFromEnvironment` and the default dial timeouts.

On the server side, `http.Server` needs its own: `ReadHeaderTimeout` (protects against slowloris), `ReadTimeout`, `WriteTimeout` and `IdleTimeout`.

For per-request control, prefer a context: `http.NewRequestWithContext(ctx, …)`. A child context's deadline is the *earlier* of its own and its parent's, so `context.WithTimeout(ctx, 2*time.Second)` never extends a tighter deadline from upstream.

### Budgets across hops
Set one deadline at the edge and let every hop spend from it:

```
edge (gateway)   deadline = now + 1s
  └─ service A   spent 50 ms, 950 ms left, keeps 50 ms to reply  → calls B with 900 ms
       └─ service B   spent 100 ms, 800 ms left                  → calls DB with ≤ 750 ms
```

Inside one hop, retries share that budget. With an overall 1 s, 3 attempts of 250 ms each and backoff caps of 100 ms and 200 ms, the worst case is 3×250 + 100 + 200 = 1050 ms. The last attempt gets cut short by the overall deadline. That's fine, as long as you know it happens and the per-attempt timeout is what you tune.

### Choosing values
Base timeouts on measured latency of the dependency (somewhat above its p99 or p99.9), not round numbers. A timeout far above real latency only delays failure; one below p99 turns normal slowness into errors and retries.

### Gotchas
- **A timeout on a write leaves the outcome unknown.** The server may have committed it. Section 3 is the fix.
- **Make sleeps cancellable.** `SleepCtx` stops early when `ctx` is done; a plain `time.Sleep` in a retry loop keeps a cancelled request alive.
- **Use `context.WithTimeoutCause`** (Go 1.21+) to record *which* timeout fired; read it back with `context.Cause(ctx)`.

**Drill:** add a `PerAttemptTimeout time.Duration` field to `Policy`. In `Retry`, when it is greater than 0, call `fn` with a child context from `context.WithTimeout(ctx, p.PerAttemptTimeout)` and cancel it right after `fn` returns (not with `defer` inside the loop). Also check `ctx.Err()` before each attempt and stop if it's set. Test that `fn` sees a deadline on its `ctx` when the field is set, and that `Retry` on an already-cancelled context calls `fn` zero times and returns an error where `errors.Is(err, context.Canceled)`.

---

## 2. What is safe to retry

### Two questions
1. **Is the failure transient?** Will the same request plausibly succeed in a moment?
2. **Could the first attempt have had an effect?** If yes, is a repeat harmless?

Only retry when the answer to 1 is yes and the answer to 2 is "no" or "harmless".

### HTTP status codes

| Status | Transient? | Retry |
|---|---|---|
| 400, 401, 403, 404, 409, 422 | no | never; mark `Permanent` |
| 408 Request Timeout | yes | if idempotent |
| 429 Too Many Requests | yes | yes, waiting at least `Retry-After` |
| 500 Internal Server Error | maybe | only if idempotent, and cautiously |
| 501 Not Implemented | no | never |
| 502, 503, 504 | yes | if idempotent (a 504 means the upstream may still have done the work) |

### Network errors
Where the error happened decides whether the request got through:
- **Failed to connect** (DNS failure, connection refused): the request never left. Safe to retry, even for a POST. In Go, `errors.As(err, &opErr)` with `var opErr *net.OpError` and `opErr.Op == "dial"` identifies it.
- **Failed after sending** (connection reset while waiting, read timeout): ambiguous. Treat like a timeout: retry only if idempotent.
- **Timeouts**: `var ne net.Error; errors.As(err, &ne) && ne.Timeout()` catches both `http.Client.Timeout` and dial timeouts.

### Retries you didn't write
`net/http`'s `Transport` already retries some requests by itself: when a *reused* idle connection turns out to be closed, and the request is idempotent (GET, HEAD, OPTIONS or TRACE, or it carries an `Idempotency-Key` or `X-Idempotency-Key` header) and its body can be replayed. Libraries, proxies, service meshes and gRPC's retry policy may also retry. Know every layer that retries before adding yours (section 5).

### gRPC
`Unavailable` is the one code designed to be retried. `DeadlineExceeded` and `Internal` are ambiguous in the same way as 504 and 500. gRPC's service config can declare a retry policy per method (`maxAttempts`, `initialBackoff`, `maxBackoff`, `backoffMultiplier`, `retryableStatusCodes`), so the client library retries for you.

**Drill:** add `func ClassifyStatus(code int) error` that returns nil for codes below 400, a plain error for 408, 429 and every 5xx except 501, and `Permanent(...)` for all other 4xx codes and 501. Write a table test that uses `IsPermanent` to check each case. Then write a test that runs `Retry` against an `httptest.Server` which answers 503 twice and then 200, using the test file's `policy(&recordingSleep{}, 5)` and an `fn` that calls the server and returns `ClassifyStatus(resp.StatusCode)`; expect 3 calls and a nil error.

---

## 3. Idempotency keys

### Idempotent is about state, not responses
An operation is idempotent if doing it twice leaves the system in the same state as doing it once. `DELETE /orders/42` is idempotent even though the second call returns 404. `POST /payments` is not: each call creates a new payment.

Ways to make a write naturally idempotent:
- **Client-chosen IDs**: `PUT /orders/{uuid}` creates or replaces; a repeat finds the existing row.
- **Upserts and unique constraints**: `INSERT … ON CONFLICT DO NOTHING` on a business key.
- **Conditional writes**: `If-Match: <etag>` or a version column, so a stale repeat is rejected instead of applied.

When none fit (payments, emails, "create" endpoints), use an idempotency key.

### How a key-based server works
The client generates a random key per *logical* operation and reuses it on every retry of that operation. The server keeps one row per key:

```sql
CREATE TABLE idempotency_keys (
  account_id   bigint      NOT NULL,
  key          text        NOT NULL,
  request_hash bytea       NOT NULL,  -- hash of method, path and body
  status       int,                   -- NULL while the first request is still running
  response     bytea,
  created_at   timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (account_id, key)
);
```

On each request:
1. Insert the key. If the insert succeeds, this is the first attempt: do the work, then store the response.
2. If the key exists and `request_hash` differs, reject it (422): the client reused a key for a different request.
3. If it exists and is still running, return 409 so the client backs off and tries again.
4. If it exists and is finished, return the stored response without doing anything.

### Gotchas
- **Scope keys** to the account or API client, or two customers' keys can collide.
- **Store the result in the same transaction as the business write** where you can. If you charge the card, crash, and never store the response, the retry charges again.
- **Expire keys** after a window longer than any client retries for (Stripe keeps them for at least 24 hours).
- **Decide what to store for failures.** Validation failures that happened before any work can be left unstored so a corrected retry with the same key is not stuck. A failure after side effects must be stored.
- **Message consumers need this too.** Most queues deliver at least once, so a consumer must deduplicate by message ID.
- **`singleflight` is not idempotency.** `golang.org/x/sync/singleflight` merges *concurrent* duplicate calls but forgets the key as soon as the call returns, so a retry a second later runs again.

**Drill:** add a `Dedup` type (a `sync.Mutex` plus `map[string]*dedupEntry`, where each entry has a `done chan struct{}`, a result string and an error) with `func (d *Dedup) Do(key string, fn func() (string, error)) (string, error)`. The first caller for a key runs `fn`; concurrent and later callers wait on `done` and get the stored result. Test with 20 goroutines calling `Do("k", …)` where `fn` increments an `atomic.Int32`: the counter must end at 1 and all callers must get the same result. A later call with the same key must also not run `fn`.

---

## 4. Exponential backoff with jitter

### The variants
From the AWS Architecture Blog's comparison, with `cap(n) = min(maxDelay, base·2^n)`:

| Strategy | Sleep before retry n | Behaviour |
|---|---|---|
| Constant | `base` | clients retry in lockstep forever |
| Exponential, no jitter | `cap(n)` | spreads attempts in time, but clients that failed together still retry together |
| Full jitter (this lesson's `Backoff`) | `random(0, cap(n))` | spreads clients out the most; the simplest good choice |
| Equal jitter | `cap(n)/2 + random(0, cap(n)/2)` | guarantees a minimum wait; spreads less |
| Decorrelated jitter | `min(maxDelay, random(base, prev·3))` | grows from the previous sleep rather than the attempt number |

In the blog's simulation, the no-jitter version was clearly the worst, and full and decorrelated jitter did best. gRPC's retry policy uses full jitter too: each retry waits `random(0, current backoff)`.

### Respect `Retry-After`
A 429 or 503 may say exactly how long to wait, as seconds or as an HTTP date:

```go
func retryAfter(h string, now time.Time) (time.Duration, bool) {
	if h == "" {
		return 0, false
	}
	if secs, err := strconv.Atoi(h); err == nil && secs >= 0 {
		return time.Duration(secs) * time.Second, true
	}
	if t, err := http.ParseTime(h); err == nil {
		return max(t.Sub(now), 0), true // built-in max: Go 1.21+
	}
	return 0, false
}
```

Use it as a *minimum*: wait `max(retryAfter, Backoff(...))`.

### Gotchas
- **Overflow.** `base << attempt` overflows `time.Duration` (an `int64` of nanoseconds): with a 100 ms base it wraps after 37 doublings, and shifts of 64 or more give 0. That's why `Backoff` doubles in a loop that stops at `maxDelay`, and why the tests call `Backoff(500, …)`.
- **Randomness in production.** Pass `rand.Int63n` from `math/rand`, or `rand.Int64N` from `math/rand/v2`: the top-level functions are safe for concurrent use. A `*rand.Rand` you create with `rand.New` is not.
- **Don't sleep past the deadline.** If the next backoff is longer than the time left on `ctx`, give up now instead of sleeping and failing anyway.
- **Full jitter can return ~0.** That's intended: on average you wait half the cap, and the spread is the point.

**Drill:** add `func DecorrelatedBackoff(prev, base, maxDelay time.Duration, rnd func(int64) int64) time.Duration` returning a random duration in `[base, 3·prev]` capped at `maxDelay` (treat `prev < base` as `base`). Test it with the existing `zeroJitter` (must return `base`) and `maxJitter` (with `prev` = `base` = 100 ms it must return 300 ms), plus a cap case. Then run it 1000 times with `rand.New(rand.NewSource(1)).Int63n` and assert every result is within `[base, maxDelay]`.

---

## 5. Retry budgets and retry storms

### Amplification
Every layer that retries multiplies load on the layers below. With `a` attempts per layer and `L` layers, the bottom service sees up to `a^L` calls per user request:

| Attempts per layer | 2 layers | 3 layers | 4 layers |
|---|---|---|---|
| 2 | 4× | 8× | 16× |
| 3 | 9× | 27× | 81× |
| 4 (3 retries) | 16× | 64× | 256× |

### How a retry storm happens
A dependency gets slightly overloaded and fails 10% of requests. Clients retry, which adds load, which raises the failure rate, which adds more retries. The feedback loop can keep the service down even after the original trigger is gone: the retries alone are enough load to stay overloaded.

### Limits that break the loop
- **Cap attempts per request.** The Google SRE book suggests at most 3 attempts.
- **Cap retries per client** with a budget: for example, retries may be at most 10% of requests over a recent window. When failures are rare, every failure can be retried; when everything fails, retries are bounded at +10% load instead of +200%.
- **Retry at one layer**, usually the one closest to the user or the one that knows whether the operation is idempotent. Lower layers return errors fast.
- **Signal "don't retry".** An overloaded service can return an error that means "overloaded, don't retry" so callers further up pass it on instead of multiplying it.
- **gRPC retry throttling** works like a budget: the client holds tokens, each failure costs 1, each success earns back a fraction, and retries stop while tokens are at or below half the maximum.

On the server side, the matching tool is load shedding: when overloaded, reject quickly with 503 / `Unavailable` (cheap) rather than accept work and time out (expensive).

**Drill:** add a `RetryBudget` type (mutex-protected counters) with `NewRetryBudget(ratio float64, minRetries int)`, `OnRequest()` and `TryRetry() bool`. `TryRetry` succeeds, and counts the retry, only while `retries < minRetries + ratio·requests`. Test: with ratio 0.1 and min 0, after 100 `OnRequest` calls exactly 10 `TryRetry` calls succeed and the 11th fails. Add a concurrent test that calls both from many goroutines under `-race`. Then add an optional `Budget *RetryBudget` field to `Policy` and make `Retry` stop (returning the last error) when `TryRetry` says no. A real budget counts over a sliding window; this one never decays, which is enough to learn the idea.

---

## 6. Circuit breakers and bulkheads

### Consecutive vs rate-based
The lesson's `Breaker` trips after `threshold` *consecutive* failures. It is simple and easy to test, but one success resets the count, so a dependency failing 50% of the time never trips it. `TestBreakerConcurrent` has this shape: half its calls fail, interleaved with successes.

Production breakers often trip on a **failure rate over a window** instead: "open if at least 20 requests in the last 10 s and over 50% failed". The minimum request count stops one failure out of one request from tripping it.

### What counts as a failure
Count failures that say the *dependency* is unhealthy: timeouts, connection errors, 5xx, `Unavailable`. Don't count failures that say the *caller* was wrong (400, 404, `Permanent` errors in this lesson). Otherwise one client sending bad input opens the breaker for everyone.

### Half-open, more carefully
- Some breakers let a small number of probes through (gobreaker's `MaxRequests`) and close only after all succeed.
- **A probe that never reports back leaves the breaker stuck.** In the lesson's design, if `fn` panics inside `Do`, `Record` never runs and `trialInFlight` stays true, so `Allow` rejects every call from then on. Protect against it with a `defer` that records a failure, or a timeout on the trial.

### Where the breaker goes
- **One breaker per dependency instance or host**, not one global one; otherwise one bad replica blocks all of them.
- **Breaker inside the retry loop**, consulted per attempt. Mark `ErrOpen` as `Permanent` for `Retry`: the breaker won't close within the retry window, so further attempts only waste time.
- **Have a fallback**: a cached value, a default, a degraded response, or a fast 503 with `Retry-After`.
- **Export the state** as a metric and log transitions; an open breaker is something to alert on.

### Bulkheads
A breaker reacts to failures; a bulkhead limits *concurrency*, so one slow dependency can only tie up its own share of goroutines and connections. The simplest version is a buffered channel used as a semaphore:

```go
var ErrBulkheadFull = errors.New("bulkhead full")

type Bulkhead struct{ slots chan struct{} }

func NewBulkhead(n int) *Bulkhead { return &Bulkhead{slots: make(chan struct{}, n)} }

func (b *Bulkhead) Do(fn func() error) error {
	select {
	case b.slots <- struct{}{}: // took a slot
	default:
		return ErrBulkheadFull // reject instead of queueing
	}
	defer func() { <-b.slots }()
	return fn()
}
```

`golang.org/x/sync/semaphore` (optional, outside the stdlib) adds weighted slots and context-aware waiting.

### Optional: a library
[`sony/gobreaker`](https://github.com/sony/gobreaker) is a widely used Go breaker. Its `Settings` include `MaxRequests` (half-open probes), `Interval` (when closed-state counts reset), `Timeout` (open-state cooldown), `ReadyToTrip` (your trip rule, e.g. a failure ratio) and `OnStateChange`. Compare it with your `Breaker` once you've done the drill; it is not needed for the drill.

**Drill:** change `Record` so a `Permanent` error (check with `IsPermanent`) is not counted as a failure: in Closed it leaves the count unchanged, and in HalfOpen it closes the breaker (the dependency did answer). Test with `NewBreaker(1, …)`: `Record(Permanent(errDown))` must leave it `Closed`, and a half-open trial through `Do` that returns `Permanent(errDown)` must close it. Then fix the stuck-probe problem: make `Do` record a failure and re-panic if `fn` panics, and test it with a `recover` in the test followed by a check that the state is `Open`, not stuck in `HalfOpen`.

---

## 7. Injectable time

### Why
Code that calls `time.Now` and `time.Sleep` directly can only be tested by really waiting. Those tests are slow, and flaky on a loaded CI machine. Injecting time lets a test move the clock forward instantly and exactly, which is how `TestBreakerHalfOpenRecovery` can check the boundary at "cooldown minus one nanosecond".

### Patterns

| Pattern | Example | Good for |
|---|---|---|
| A function field | `now func() time.Time` in `Breaker` | code that only reads the time |
| A sleep function | `Policy.Sleep` | code that waits; the fake records delays instead |
| A `Clock` interface | `Now()`, `NewTimer(d)`, `AfterFunc(d, f)` | code with timers and tickers; needs a fake that fires timers when advanced |

Keep the injected surface small. A function field is often enough and needs no interface.

### Gotchas
- **Fakes must be concurrency-safe if the code under test is.** The test file's `fakeClock` has no lock. That's fine while no test calls `Advance` concurrently with the breaker, and a data race the moment one does.
- **Read the clock once per decision.** Calling `now()` twice in one function can see two different times and make inconsistent decisions; take `t := b.now()` and reuse it.
- **Monotonic time.** `time.Now()` includes a monotonic reading, so `Sub` between two real `time.Now()` values is immune to wall-clock jumps (NTP corrections). Fake times built with `time.Unix` have no monotonic reading, which is fine for tests but is a reason to never build production deadlines from parsed wall-clock times.
- **Newer Go:** Go 1.25 added `testing/synctest`, which runs a test in a "bubble" with a fake clock so even `time.Sleep` and timers advance instantly. This module targets Go 1.23, so it's outside this lesson.

**Drill:** first add a test where one goroutine calls `clk.Advance(time.Millisecond)` in a loop while 20 others call `b.Do` with an `fn` that returns `errDown`, on a breaker built with `clk.Now` and `NewBreaker(1, time.Millisecond, …)`. Run it with `go test -race` and read the report: `Advance` writes `c.t` while `Now`, called inside `Allow` and `trip`, reads it. Then add a `sync.Mutex` to `fakeClock`, lock it in both `Now` and `Advance`, and confirm the race report is gone.

---

## Further reading
- [AWS Architecture Blog: Exponential Backoff And Jitter](https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/)
- [Google SRE book: Handling overload](https://sre.google/sre-book/handling-overload/)
- [Google SRE book: Addressing cascading failures](https://sre.google/sre-book/addressing-cascading-failures/)
- [gRPC: Retry](https://grpc.io/docs/guides/retry/)
- [gRPC: Deadlines](https://grpc.io/docs/guides/deadlines/)
- [Go blog: Go Concurrency Patterns: Context](https://go.dev/blog/context)
- [Go: package `net/http`](https://pkg.go.dev/net/http)
- [Stripe: Idempotent requests](https://docs.stripe.com/api/idempotent_requests)

Back to [the lesson](README.md).
