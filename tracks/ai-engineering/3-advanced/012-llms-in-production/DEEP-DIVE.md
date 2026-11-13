# 012 · Deep dive: LLMs in production

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/prod.py` you can check with `uv run pytest 3-advanced/012-llms-in-production` (run from `tracks/ai-engineering`). Put your new tests in a `test_drills.py` next to `test_lesson.py`: the shared `load` fixture works there too, and you can copy the `Flaky` and `FakeClock` helpers. Everything is driven by fakes and injected clocks, so no API key is needed and no test sleeps. Run drills without `--solution`, since the reference solution doesn't have your extensions.

Contents:
1. [Retries, done right](#1-retries-done-right)
2. [Fallbacks](#2-fallbacks)
3. [Rate limits are capacity planning](#3-rate-limits-are-capacity-planning)
4. [Observability: one structured record per call](#4-observability-one-structured-record-per-call)
5. [Alerting on symptoms](#5-alerting-on-symptoms)
6. [Change management for prompts and models](#6-change-management-for-prompts-and-models)
7. [Degrading gracefully and circuit breakers](#7-degrading-gracefully-and-circuit-breakers)

---

## 1. Retries, done right

### What the SDK already does
The `anthropic` client retries by itself. Knowing the defaults avoids stacking a second retry layer on top by accident:

| Setting | Default | Change it with |
|---|---|---|
| `max_retries` | 2 (so up to 3 attempts) | `anthropic.Anthropic(max_retries=0)` or per call: `client.with_options(max_retries=0).messages.create(...)` |
| `timeout` | 10 minutes for reads (5 s to connect) | `anthropic.Anthropic(timeout=60.0)` or `client.with_options(timeout=...)` |
| Retried | Connection errors, timeouts, 408, 409, 429 and 5xx | n/a |
| Wait | Honors `retry-after` (and `retry-after-ms`) when sent, else exponential backoff with a little jitter | n/a |

It also honors an `x-should-retry` response header when the server sends one. The lesson's `is_retryable` only looks at the status code. That's fine for learning, but it's one reason to keep the SDK's retries when you can, and own the loop only when you need custom behavior (a deadline, a retry budget, a fallback).

### The SDK's error classes
In the Python SDK, a status error carries `status_code`, `response` (with headers) and a `type` string such as `"overloaded_error"` or `"rate_limit_error"`. Catch specific classes first:

```python
try:
    response = client.messages.create(**request)
except anthropic.RateLimitError as exc:          # 429
    wait = exc.response.headers.get("retry-after")
    ...
except anthropic.InternalServerError as exc:     # 5xx; OverloadedError (529) is a subclass
    ...
except anthropic.APIStatusError as exc:          # other HTTP errors: usually a bug in the request
    ...
except anthropic.APIConnectionError:             # network problems; APITimeoutError is a subclass
    ...
```

### Retry multiplication
Retries at different layers multiply. The SDK (3 attempts) inside your loop (4 attempts) inside a job queue that retries failed jobs (3 times) is 36 calls for one request during an outage. Pick **one** layer to own retries per call path and set the others to 0.

### Deadlines beat attempt counts
"4 attempts" can mean 4 seconds or 2 minutes, depending on backoff and `Retry-After`. A user-facing request has a time budget, so give the retry loop a deadline: before sleeping, check whether the sleep plus a minimal attempt still fits. If not, fail now and let the caller fall back.

### Side effects
Retrying `messages.create` is safe: a model call has no side effects on your systems. Retrying the *tools* an agent calls isn't, unless they're idempotent. Give side-effecting tools idempotency keys derived from the task, not from the attempt.

**Drill:** add a `deadline_s: float | None = None` parameter and a `clock=time.monotonic` parameter to `call_with_retries`. Record `start = clock()`. Before each sleep, if `deadline_s` is set and `clock() - start + delay > deadline_s`, re-raise the last error instead of sleeping. Test it with a `FakeClock` and a fake `sleep` that advances the clock: with `retry_after=7.0` on every error and `deadline_s=10`, expect exactly one sleep and two calls.

---

## 2. Fallbacks

### When to fall through
`call_with_fallback` moves to the next model only on retryable errors. The reasoning per status:

| Error | Another model would... | Fall back? |
|---|---|---|
| 529 overloaded, 5xx | Likely succeed: the failure is that model's capacity | Yes |
| 429 rate limited | Possibly succeed: limits can differ per model | Yes, but check you're not just moving the overload |
| Timeout / connection error | Maybe; if the network is down, everything fails | Yes, with a short deadline |
| 400, 401, 403, 404, 413 | Fail the same way | No: fix the request |
| `stop_reason="refusal"` | Not an error; a decision about the content | Not with this code; the API's server-side `fallbacks` option (lesson 001) handles refusals |

### What changes when you fall back
- **Quality.** The fallback model must pass the same eval. If it doesn't, a degraded answer may be worse than "try again later".
- **Cost.** Prices differ per model. Log the model actually used so cost reports stay correct.
- **Cache.** Prompt caches are per model, so the first fallback calls pay full input price and higher latency.
- **Prompt.** A prompt tuned for one model may need small changes for another. Keep per-model prompt variants under version control if they differ.
- **Request features.** Not every model supports every parameter. A request that's valid for the primary can be a 400 on the fallback. Test the fallback path in CI, not only during an incident.

### Combining retries and fallback
The usual shape is `call_with_fallback(lambda model: call_with_retries(lambda: call(model)), models)`: a few quick retries on the primary, then move on. Keep the primary's retries short, or users wait through the full backoff before the fallback even starts.

**Drill:** add an optional `on_fallback=None` callback to `call_with_fallback`, called as `on_fallback(model, exc)` each time a model fails with a retryable error and there is another model to try. Test that it fires once (with `"primary"` and a 529) in the lesson's overload scenario, never for the 400 case, and once in the two-model all-fail case (not after the last model).

---

## 3. Rate limits are capacity planning

### What's limited
Anthropic rate-limits each organization per model class on requests per minute (RPM), input tokens per minute (ITPM) and output tokens per minute (OTPM), with limits that grow with your usage tier. The rate limits page explains the details, including how cached input tokens count toward ITPM. Responses carry headers showing where you stand, such as `anthropic-ratelimit-requests-remaining` and `anthropic-ratelimit-input-tokens-remaining`, and a 429 comes with `retry-after`.

### The token bucket
`TokenBucket` holds up to `capacity` tokens and refills continuously at `refill_per_s`. A request takes `n` tokens if they're there. It allows bursts up to `capacity` and a sustained rate of `refill_per_s`. Use one bucket per limit you care about:

```python
rpm = TokenBucket(capacity=50, refill_per_s=50 / 60)
itpm = TokenBucket(capacity=40_000, refill_per_s=40_000 / 60)

def admit(estimated_input_tokens: int) -> bool:
    # Check both before taking from either, or a failed second check wastes the first.
    ...
```

(The numbers here are placeholders. Use the limits shown for your organization in the Console.)

### Gotchas
- **A request bigger than `capacity` never fits.** `try_acquire(n)` with `n > capacity` returns `False` forever, and a caller that loops on it hangs. Reject it explicitly.
- **One process, one bucket.** A bucket in memory limits one process. Ten replicas each think they own the whole limit. Use a shared limiter (for example in Redis), or give each replica a share of the limit.
- **Output tokens aren't known in advance.** Admit on an estimate (`max_tokens` is the safe upper bound) and correct afterwards from `usage`.
- **Separate traffic classes.** Interactive requests and background jobs shouldn't share one bucket on equal terms. Give background work its own smaller bucket, or move it to the Batches API (lesson 011), which has its own limits.

**Drill:** add `TokenBucket.wait_time(n: float = 1) -> float`, the seconds until `n` tokens will be available (0.0 if they already are), without taking any. Raise `ValueError` if `n > capacity`. Test with a `FakeClock`: a bucket of capacity 3 refilling at 1/s, drained by three `try_acquire()` calls, reports `wait_time() == 1.0`, then `0.0` after you set `clock.now = 1.0`.

---

## 4. Observability: one structured record per call

### The record
`log_record` builds one flat dict per call: request ID, model, prompt version, status, latency, token counts and cost. Flat and structured matters: you'll group by every one of these fields.

| Field | Answers |
|---|---|
| `request_id` (`response._request_id`) | "What did the provider see?" when you open a support ticket |
| `model` | Fallback rate; cost per model |
| `prompt_version` | "Quality dropped on Tuesday: what changed?" |
| `status` | Error rates by type (`ok`, `429`, `529`, `connection`) |
| `latency_ms` | p50/p95 per route |
| token counts incl. `cache_read_input_tokens` | Cost per route, cache hit rate |
| `cost_usd` | Budget tracking |

Add what your product needs to slice by: route or feature, tenant, task ID (to join retries and agent iterations), `stop_reason`, and whether a guardrail tripped (lesson 010).

### Text is not metadata
Don't log prompt and response text by default. It contains user data, and logs are widely readable and long-lived. If you need text for debugging and evals, sample it into a separate store with restricted access, a short retention period and PII redaction.

### Prompt versions
A prompt version should change whenever anything that shapes the model's behavior changes: system prompt, tool definitions, examples, model, key parameters. A content hash does that automatically and can't be forgotten:

```python
import hashlib, json

def prompt_version_of(config: dict) -> str:
    canonical = json.dumps(config, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()[:12]
```

Pair the hash with a human-readable name in your release notes.

### Tracing
For agent loops and RAG pipelines, a trace shows how one task's calls nest: retrieval, model calls, tool calls, retries. The Python SDK can emit OpenTelemetry spans (see the docs for setup). If you already run an OpenTelemetry backend, this gives you per-call timing and token counts inside the same traces as the rest of your service.

**Drill:** add `prompt_version_of(config: dict) -> str` to `exercise/prod.py` as above. Test that two dicts with the same content in different key order give the same version, that changing one character of the system prompt changes it, and that the result is 12 lowercase hex characters. Then use it in a `log_record` call in your test and check the field.

---

## 5. Alerting on symptoms

### Alert on what users feel
Page on symptoms, investigate causes. For an LLM feature:

| Signal | Example threshold | Why |
|---|---|---|
| Error rate | > 5% over 10 minutes | Users see failures |
| p95 latency | > 2× the normal p95 for 10 minutes | Users wait |
| `refusal` / `max_tokens` rate | Clear rise from baseline | Prompt or traffic changed |
| Cost per day | > budget, or > 1.5× the 7-day average | Runaway loops, broken caching, longer outputs |
| Fallback rate | Any sustained rise | Primary model trouble; quality may be lower |
| Quality signals | Thumbs-down rate, guardrail trips, online eval score | HTTP 200 doesn't mean a good answer |

The thresholds are examples. Set yours from your own baseline.

### Gotchas
- **Small numbers.** One error in two requests is a 50% error rate. Require a minimum number of requests in the window before an error-rate alert can fire.
- **Averages hide tails.** Alert on p95, not mean latency (lesson 011).
- **Cost alerts need cost in the logs.** That's why `log_record` computes `cost_usd` at write time from the model actually used.
- **Every alert needs an action.** If nobody knows what to do when it fires, it'll be muted within a month. Link a runbook from each alert.

**Drill:** add `check_alerts(summary: dict, max_error_rate: float, max_p95_ms: float, min_requests: int = 20) -> list[str]`. It returns `"error_rate"` and/or `"p95_latency"` for the thresholds `summarize`'s output exceeds, and returns `[]` when `summary["requests"] < min_requests`. Test it with the 20-record list from `test_summarize`: `max_error_rate=0.01, max_p95_ms=1000` fires both, `min_requests=50` fires none.

---

## 6. Change management for prompts and models

### Prompts and models are deployments
A prompt edit can change behavior as much as a code change, and it doesn't show up in a type checker. Treat it like code:

1. **Version it** (section 4) and review it in a pull request.
2. **Gate it on the eval** in CI (lesson 008): no critical regressions, no drop in pass rate.
3. **Roll it out gradually**: a feature flag or a percentage of traffic.
4. **Compare dashboards by `prompt_version`**: error rate, latency, cost, quality signals.
5. **Keep the previous version deployable**, so rollback is a config change, not a revert-and-redeploy.

### Canary by stable hashing
Route a fixed share of users to the new version, and keep each user on the same version across requests, so their experience is consistent and the comparison is clean:

```python
import hashlib

def in_canary(user_id: str, percent: float, salt: str = "prompt-v2") -> bool:
    bucket = int(hashlib.sha256(f"{salt}:{user_id}".encode()).hexdigest(), 16) % 10_000
    return bucket < percent * 100
```

Change the `salt` per experiment, so the same users aren't always the guinea pigs.

### Model upgrades
- **Pin exact model IDs** in config. Don't let "whatever is newest" reach production unplanned.
- **A new model is a planned change**: run the eval, check the API differences in the migration guide (parameters and behaviors do change between models), roll out like a prompt change.
- **Watch retirement dates.** Older models are deprecated and retired with notice. Put the dates in your team calendar and migrate before they arrive.

**Drill:** add `in_canary(user_id, percent, salt="prompt-v2")` from above. Test that it's stable (same input, same answer), that `percent=0` puts nobody in and `percent=100` puts everybody in, and that over `f"user-{i}"` for 10,000 users, `percent=10` puts between 9% and 11% in. Then check that changing the salt changes *which* users are in.

---

## 7. Degrading gracefully and circuit breakers

### Decide the fallback experience in advance
When the model is unavailable (all fallbacks failed, or a breaker is open), what does the user see?

| Option | Good for |
|---|---|
| A cached or precomputed answer | FAQs, summaries that don't need to be fresh |
| A non-LLM path | Keyword search instead of RAG answers; rules instead of classification |
| A clear "try again" message | Low-stakes features |
| Queue the work, notify when done | Background tasks, reports |
| Hand off to a human | Support, anything with money involved |

Make it a product decision, written down, not whatever the exception handler happens to do.

### Circuit breakers
A breaker stops calling a dependency that's failing, so you don't spend every user's time budget on doomed calls, and so you stop adding load to an overloaded upstream.

```
CLOSED --(N consecutive failures)--> OPEN --(after reset_after_s)--> HALF_OPEN
   ^                                   ^                                 |
   |                                   +------(trial call fails)---------+
   +----------------------(trial call succeeds)--------------------------+
```

- **Closed:** calls go through; count failures.
- **Open:** calls fail immediately without touching the network; serve the degraded path.
- **Half-open:** after a cool-down, let one trial call through. Success closes the breaker; failure re-opens it.

Count only failures that say something about the dependency's health (5xx, 529, timeouts), not 400s caused by your own bad requests. Use one breaker per model (or per model and region), so a primary outage opens only the primary's breaker and the fallback keeps working.

**Drill:** add a `CircuitBreaker(failure_threshold: int, reset_after_s: float, clock=time.monotonic)` with `allow() -> bool`, `record_success()` and `record_failure()`, and a `state` attribute (`"closed"`, `"open"`, `"half_open"`). Test with a `FakeClock` and `failure_threshold=3, reset_after_s=30`: three failures open it (`allow()` is `False`); at `clock.now = 30` one `allow()` returns `True` and the state is `"half_open"`; a success closes it, while a failure instead re-opens it until 30 s later.

---

## Further reading
- [Errors (Claude docs)](https://platform.claude.com/docs/en/api/errors)
- [Rate limits (Claude docs)](https://platform.claude.com/docs/en/api/rate-limits)
- [Models overview (Claude docs)](https://platform.claude.com/docs/en/about-claude/models/overview)
- [OpenTelemetry (Claude docs)](https://platform.claude.com/docs/en/manage-claude/opentelemetry)
- [anthropic-sdk-python README: retries, timeouts and error handling](https://github.com/anthropics/anthropic-sdk-python)
- [Exponential backoff and jitter (AWS Architecture Blog)](https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/)
- [Google SRE book: Handling overload](https://sre.google/sre-book/handling-overload/)
- [CircuitBreaker (Martin Fowler)](https://martinfowler.com/bliki/CircuitBreaker.html)

Back to [the lesson](README.md).
