# 012 · LLMs in production

> Track: `ai-engineering` · Level: advanced · Time: ~35 min

## Why it matters (2 min)
In production, a model API is a remote dependency like any other. It gets overloaded (529), rate-limits you (429), times out, and changes behavior when you change a prompt. The features that survive are the ones built with the usual reliability tools (retries, fallbacks, rate limits, observability) plus a few LLM-specific ones. Deciding the failure behavior, the alerts and the rollout plan is operations judgment, and it stays with the team that gets paged.

## Core concepts (12 min)

**Retries, done right.**
- Retry only what can succeed next time: 408, 409, 429 and 5xx (including 529 *overloaded*). A 400 is a bug, and retrying it just burns money.
- Use **exponential backoff with jitter**, and honor `Retry-After` when the server sends it.
- **Don't stack retries.** The Python SDK already retries twice by default (`max_retries=2`). If you add your own loop, set the SDK's to 0 or you get 3 × 4 = 12 attempts per call. The same applies to retries at the gateway and job-queue layers.
- Set **timeouts** deliberately (`anthropic.Anthropic(timeout=...)`, default 10 minutes). For long outputs, stream instead of raising the timeout.
- Retrying a model call is safe. Retrying a **tool side effect** (refund, email) isn't, unless that tool is idempotent (idempotency keys).

**Fallbacks.** If the primary model is overloaded or down, fall through to another model, but only on retryable errors (a 400 would fail everywhere). Know the costs: the fallback must also pass your eval, its prompt cache is cold (caches are per model), and its price differs. Refusals are different: the server-side `fallbacks` option from lesson 001 handles those. Your code handles outages.

**Rate limits are capacity planning.** Organisations have requests-per-minute and input/output-tokens-per-minute limits. Shape traffic *before* it hits them: a client-side **token bucket**, a queue for background work, the Batches API for bulk jobs. Each 429 you avoid is latency you don't add to a user request.

**Observability: log metadata on every call.**

| Log | Why |
|---|---|
| `request_id` (`response._request_id`) | Ties your logs to the provider's for support tickets |
| model, prompt version (lesson 003) | "Quality dropped on Tuesday": which prompt or model changed? |
| usage incl. cache reads, cost | Cost per feature, per tenant, per prompt version; cache hit rate (lesson 011) |
| latency, `stop_reason`, status | p95 alerts, truncation and refusal rates |

Don't log prompt and response *text* by default: it contains user PII (lesson 010). Sample it into a restricted, retention-limited store if you need it for debugging and evals. OpenTelemetry tracing works well here (the SDK can emit spans).

**Alert on symptoms users feel:** error rate, p95 latency, refusal/`max_tokens` rate, cost per day vs budget, and quality signals (thumbs-down rate, guardrail trips, online eval scores). An LLM can return HTTP 200 with garbage, so quality needs monitoring too.

**Change management.** Prompts, models and retrieval settings are deployments. Gate them on the eval (lesson 008) in CI, roll out behind a flag or canary, compare quality, cost and latency dashboards by prompt version, and keep the previous version ready to roll back. Pin model IDs explicitly. When a provider ships a new model, migrating to it is a planned change with an eval run, not a silent upgrade.

**Degrade gracefully.** Decide in advance what users see when the model is unavailable: a cached answer, a simpler non-LLM path, a "try again" message, or a human handoff. Circuit breakers (stop calling a failing dependency for a while) keep a dying upstream from dragging the rest of your service down with it.

## Hands-on (15–20 min)
Implement the TODOs in `exercise/prod.py`:

1. `is_retryable`, `backoff_delay` and `call_with_retries`: honor `Retry-After`, no sleep after the last attempt, never retry 4xx bugs.
2. `call_with_fallback`: fall through only on retryable errors.
3. `TokenBucket.try_acquire`: a rate limiter with an injectable clock (works for request or token budgets).
4. `log_record` and `summarize`: structured, PII-free logs and a health summary (error rate, p95, cost by prompt version).

```bash
cd tracks/ai-engineering
uv run pytest 3-advanced/012-llms-in-production
```

**Try it live (optional):** `uv run python 3-advanced/012-llms-in-production/exercise/prod.py` runs a real call with your retry, fallback and rate-limit wrappers, and prints the summary.

## Check yourself
1. During an incident, the provider returns 529 for 2 minutes. Your service retries 3 times with no jitter, the SDK retries 2 more inside each attempt, and 2,000 workers all do this. What happens, and what do you change?
2. Why fall back to a second model on 529 but not on 400?
3. Cost doubled overnight with no traffic change. Which fields in your logs find the cause fastest?

<details>
<summary>Answers</summary>

1. A synchronised retry storm: 2,000 × 3 × 3 requests arriving in lockstep, which prolongs the overload and burns your rate limit. Use one retry layer (SDK `max_retries=0` if you own the loop), full jitter, `Retry-After`, a retry budget or circuit breaker, and a fallback model or graceful degradation for user-facing paths.
2. 529 means *that model* is temporarily overloaded, so another model may well succeed. 400 means the request itself is invalid (bad parameter, too long), so it fails on every model and the fallback only adds latency and noise. Fix the bug.
3. `cost_usd` and tokens grouped by `prompt_version` and `model` (did a deploy change the prompt or the routing?), plus `cache_read_input_tokens` (did a change break caching?) and `output_tokens` (did answers get longer?).

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (retries, fallbacks, rate limits, observability, alerting, change management, graceful degradation and circuit breakers), each with a drill
- [Errors and rate limits](https://platform.claude.com/docs/en/api/errors)
- [Exponential backoff and jitter (AWS)](https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/)

## Next
Track complete: that was the last AI engineering lesson. Go back to [ROADMAP.md](../../../../ROADMAP.md) to pick your next track, or revisit any lesson's "Go deeper" links.
