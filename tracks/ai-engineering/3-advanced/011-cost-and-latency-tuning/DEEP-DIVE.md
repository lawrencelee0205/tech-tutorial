# 011 · Deep dive: Cost and latency tuning

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/tuning.py` you can check with `uv run pytest 3-advanced/011-cost-and-latency-tuning` (run from `tracks/ai-engineering`). Put your new tests in a `test_drills.py` next to `test_lesson.py`: the shared `load` fixture works there too. No API key is needed. Run drills without `--solution`, since the reference solution doesn't have your extensions.
>
> Prices: this page reasons in tokens and in the multipliers the lesson already uses. For dollar figures, use the `PRICES` table in `tuning.py` for the exercises, and the official [pricing page](https://platform.claude.com/docs/en/about-claude/pricing) for anything real.

Contents:
1. [Measure first: cost per completed task](#1-measure-first-cost-per-completed-task)
2. [How prompt caching works](#2-how-prompt-caching-works)
3. [The Batches API](#3-the-batches-api)
4. [Effort and output length](#4-effort-and-output-length)
5. [Routing by evidence](#5-routing-by-evidence)
6. [Latency anatomy, streaming and percentiles](#6-latency-anatomy-streaming-and-percentiles)

---

## 1. Measure first: cost per completed task

### Read `usage`, don't estimate
Every response carries a `usage` object. These are the fields you bill from:

| Field | What it counts | Billed at |
|---|---|---|
| `input_tokens` | Input *after* the last cache breakpoint (the uncached part) | Input price |
| `cache_creation_input_tokens` | Input written to the cache on this request | Cache-write price (1.25× input for the 5-minute TTL) |
| `cache_read_input_tokens` | Input read from the cache | Cache-read price (a small fraction of input) |
| `output_tokens` | Everything the model generated, **including thinking** | Output price |

Two gotchas:
- **Thinking is output.** On `claude-opus-5-5` thinking is always on, and by default its text is omitted from the response, but the tokens still count in `output_tokens`. You pay for reasoning you don't see.
- **`input_tokens` alone undercounts.** With caching on, most of the prompt may be in the two cache fields. A dashboard that only sums `input_tokens` shows a suspiciously cheap prompt.

### The unit that matters
A *task* (a resolved ticket, an answered question, a finished agent run) can take several requests: retries, tool loops, a judge call, a fallback. Cost per request hides all of that. Compute:

```
cost per completed task = total cost of every request for those tasks / number of tasks that succeeded
```

A model that is half the price per request but needs two attempts per success isn't cheaper. An agent run that fails after 12 iterations still cost 12 iterations.

### What to tag
To slice cost later, every logged request needs: the feature or route, the prompt version, the model, the tenant, and a task ID that ties retries and loop iterations together (lesson 012 builds the log record).

**Drill:** add `cost_per_task(model: str, attempts: list[tuple[str, object, bool]]) -> float` where each attempt is `(task_id, usage, succeeded)`. Return the summed `request_cost` of *all* attempts divided by the number of distinct task IDs with at least one successful attempt; raise `ValueError` if none succeeded. Test with two tasks where one needs a failed attempt first: the result must be higher than the average cost per request.

---

## 2. How prompt caching works

### The mechanism
The API caches the rendered prompt *prefix* up to each `cache_control` breakpoint, in the order `tools` → `system` → `messages`. A later request reads the cache only if its prefix up to that point is **byte-identical**. Any change at position N invalidates everything after N.

```
[tools][system: instructions][system: reference ◆][messages: question]
                                               ▲ breakpoint: everything left of it is cached
```

`build_cached_request` follows this: stable instructions and reference first, breakpoint on the reference block, the question (which changes every time) after it.

### Rules and limits

| Rule | Detail |
|---|---|
| Breakpoints | At most 4 `cache_control` markers per request |
| Minimum size | A model-dependent minimum; shorter prefixes silently don't cache (`MIN_CACHEABLE_TOKENS` in the exercise). Check the docs for your model |
| TTL | 5 minutes by default; `{"type": "ephemeral", "ttl": "1h"}` for an hour. A read refreshes the timer |
| Write cost | 1.25× input for the 5-minute TTL, 2× for the 1-hour TTL |
| Scope | Per model. A fallback to another model starts cold |
| Automatic mode | A top-level `cache_control={"type": "ephemeral"}` on the request places the breakpoint on the last cacheable block for you |
| Lookback | Each breakpoint looks back a limited number of content blocks (20) for an earlier entry. Very long single turns can miss it |

### Break-even
Writing costs more than not caching, so a cached prefix must be *read* to pay off. With the 5-minute TTL, two requests within the TTL already save money (1.25× + one cheap read, versus 2× uncached). With the 1-hour TTL the write costs 2×, so you need at least three. Choose the TTL by the gap between requests that share a prefix: if they come more often than every 5 minutes, the 5-minute TTL stays warm on its own.

### Silent cache busters
The cache fails quietly: no error, just `cache_read_input_tokens == 0`. Common causes:
- A timestamp, request ID or user name in the system prompt (`find_cache_busters` checks for some of these).
- JSON serialized without `sort_keys=True`, or a dict built in varying order.
- A tool list that's assembled in a different order per request, or that changes per user.
- Changing model, or changing parameters that affect the cached prefix, between requests.

Watch the ratio `cache_read_input_tokens / (cache_read_input_tokens + cache_creation_input_tokens + input_tokens)` per route. A drop after a deploy points straight at the change.

**Drill:** add a `ttl: str = "5m"` parameter to `caching_savings`. For `"1h"`, the write price is 2× the model's input price instead of `PRICES[model]["cache_write"]`; any other value raises `ValueError`. Test on `claude-opus-5-5` with a 20,000-token prefix (suffix and output can be 0): at `n_requests=2` the 5-minute TTL saves money but the 1-hour TTL doesn't, and at `n_requests=3` both save.

---

## 3. The Batches API

### What it is
`client.messages.batches.create(requests=[...])` submits many Messages requests at once. Each request has a `custom_id` and the usual `params`. They're processed asynchronously and billed at **50%** of normal prices on all tokens.

| Property | Value |
|---|---|
| Size | Up to 100,000 requests or 256 MB per batch |
| Turnaround | Most batches finish within an hour; the limit is 24 hours |
| Results | Available for 29 days; stream them with `client.messages.batches.results(batch_id)` |
| Status | Poll `client.messages.batches.retrieve(batch_id).processing_status` until `"ended"` |

```python
batch = client.messages.batches.create(
    requests=[
        {"custom_id": f"ticket-{t.id}", "params": build_cached_request(INSTRUCTIONS, REFERENCE, t.text)}
        for t in tickets
    ]
)
# later, once processing_status == "ended":
for result in client.messages.batches.results(batch.id):
    if result.result.type == "succeeded":
        save(result.custom_id, result.result.message)
    else:                                  # "errored", "canceled" or "expired"
        retry_later(result.custom_id)
```

### Gotchas
- **Results come back in any order.** Key them by `custom_id`, never by position.
- **Some requests fail individually.** A batch can end with a mix of `succeeded`, `errored` and `expired` results. Retry the failures, ideally in the next batch.
- **Make `custom_id` meaningful and unique.** It's your join key back to the source row.
- **Caching still works with batches**, but requests run concurrently, so cache hits are less predictable than in a sequential loop. Check the docs and measure `usage` in the results.

### Good fits
Eval runs (lesson 008), backfills, nightly classification, re-indexing with contextual summaries (lesson 007). Anything where nobody waits for the answer.

**Drill:** add `build_batch(instructions: str, reference: str, questions: dict[str, str]) -> list[dict]` that maps `{custom_id: question}` to a list of `{"custom_id": ..., "params": build_cached_request(...)}`. Raise `ValueError` if any `custom_id` is empty or longer than 64 characters. Test that the IDs match the input keys, that every `params` has the same `system` (so they share a cache prefix), and that the batch cost from `request_cost(..., batch=True)` is half the normal cost for the same usage.

---

## 4. Effort and output length

### Effort
`output_config={"effort": ...}` controls how much the model thinks and how much it writes overall. Levels are `low`, `medium`, `high`, `xhigh` and `max`. On `claude-opus-5-5`:
- Thinking can't be turned off; effort is the control.
- The default is `medium`, so set it explicitly when you mean something else.

Lower effort means fewer thinking tokens, fewer and more consolidated tool calls, terser answers, and lower latency. It can cost quality on hard tasks. Simple tasks (classification, extraction, short chat answers) often do just as well at `low`. As always, the eval decides, per route.

### Output length
Output tokens are priced several times higher than input tokens, and they set most of the latency (section 6). Levers:
- **Ask for brevity** in the prompt, specifically: "Answer in at most two sentences", "Return only the JSON".
- **Structured outputs** remove preamble and formatting tokens entirely.
- **`max_tokens`** is a safety cap, not a style control. The model doesn't see it, so hitting it truncates mid-sentence with `stop_reason="max_tokens"`. Set it high enough that normal answers never reach it, and treat `max_tokens` stops as a bug signal.

### Trimming input
Input is cheaper per token but usually larger. Common waste: whole documents where one section would do, verbose tool results (lesson 009), chat history nobody needs, and few-shot examples that no longer help. Remove one at a time and re-run the eval.

### Order of levers
Free wins first (caching, trimming, sensible `max_tokens`, batching non-interactive work), then the ones that can cost quality (effort, then model choice), each checked with the eval.

**Drill:** add an optional `effort: str | None = None` parameter to `build_cached_request`. When given, add `"output_config": {"effort": effort}` to the request, and raise `ValueError` for values outside `{"low", "medium", "high", "xhigh", "max"}`. Test that `effort="low"` sets it, that the default request has no `output_config` key, and that `test_build_cached_request_layout` still passes.

---

## 5. Routing by evidence

### The procedure
1. Pick the task (one route, not "the app").
2. Run the same eval (lesson 008) on each candidate model and effort level.
3. Discard candidates below the quality bar.
4. Pick the cheapest of the rest, by cost per *completed* task.

`cheapest_passing_model` does steps 3 and 4 with per-request cost. That's right when a failure is simply a worse answer. When failures are *detectable* and retried (a schema check fails, a validator rejects the output), a low pass rate also means more attempts.

### Cost per success
If you retry until a detectable success and attempts are roughly independent, the expected number of attempts is `1 / pass_rate`. So:

```
expected cost per success = cost per attempt / pass_rate
```

A model at half the price with a 45% pass rate costs more per success than one at full price with 95%.

### Practical trade-offs

| Option | Upside | Downside |
|---|---|---|
| One strong model, lower effort | One prompt, one cache, one eval | May leave savings on the table for trivial routes |
| Per-route model choice | Cheapest model that passes each route | Multiple prompts to maintain; each needs its own eval |
| Cascade (cheap first, escalate on low confidence) | Cheap for easy inputs | Needs a reliable escalation signal; caches are per model, so escalations start cold |

Try "the strongest model at lower effort" before building a cascade. It's often enough, and it's far simpler.

### Re-run on every model change
A routing decision is a measurement at one point in time. New models, new prompts and shifting traffic all change it. Keep the eval in CI (lesson 012) so the decision gets re-checked.

**Drill:** add `cost_per_success(model: str, pass_rate: float, avg_input: int, avg_output: int) -> float` (USD per success, using `PRICES` and the formula above; raise `ValueError` if `pass_rate <= 0`). Test with the lesson's prices: Sonnet at 0.45 must cost more per success than Opus at 0.95, even though Sonnet is half the price per request. Then compare with `cheapest_passing_model`, which ignores pass rate above the bar.

---

## 6. Latency anatomy, streaming and percentiles

### Where the time goes
```
total ≈ time to first token + output_tokens / output speed
time to first token ≈ network + queueing + prefill (reading the input) + thinking before the first visible token
```

| Lever | Shortens |
|---|---|
| Fewer output tokens | The second term, usually the largest |
| Prompt caching | Prefill, so time to first token |
| Lower effort | Thinking time, and often output length |
| Streaming | Nothing in total, but the user reads from the first token |
| Parallel calls | Wall-clock time of independent steps |
| Fast mode (research preview, premium price; check the docs for model support) | Output speed |

### Streaming in the SDK
```python
with client.messages.stream(**build_cached_request(instructions, reference, question)) as stream:
    for text in stream.text_stream:
        print(text, end="", flush=True)
    message = stream.get_final_message()   # full Message, with usage and stop_reason
```

Streaming also avoids HTTP timeouts on long outputs, which is why large `max_tokens` values effectively require it in the SDK. Measure time to first token on the client: record the time when the first text arrives, not when the request returns.

### Percentiles, not averages
LLM latency has a long tail: a few requests think longer, write more or wait in a queue. `percentile` uses the nearest-rank method. In the lesson's test data, nine requests take about a second and one takes 9.5 s. The mean is about 2.0 s, which describes no actual request. p50 is 1.1 s and p95 is 9.5 s, which tells the real story.

Report p50, p95 and p99 per route, and alert on p95 (lesson 012). With fewer than ~100 samples, p99 is just "the worst one or two"; say so on the dashboard.

### Latency budgets
Work backwards from the experience you want. If an answer must finish within 5 s and time to first token is 0.8 s at 60 tokens per second, you have about 250 output tokens. That's a product constraint to give the prompt ("at most three sentences"), not just a number to monitor.

**Drill:** add `max_output_for_slo(slo_s: float, ttft_s: float, output_tokens_per_s: float) -> int` that returns the largest whole number of output tokens that fits the latency target (0 if `ttft_s >= slo_s`). Test that `max_output_for_slo(5.0, 0.8, 60)` is 252 and that feeding the result into `estimate_latency` gives a total of at most 5.0. Then add `latency_report(values)` returning `{"p50", "p95", "p99"}` via `percentile`, and test it on the lesson's latency list.

---

## Further reading
- [Pricing (Claude docs)](https://platform.claude.com/docs/en/about-claude/pricing)
- [Prompt caching (Claude docs)](https://platform.claude.com/docs/en/build-with-claude/prompt-caching)
- [Batch processing (Claude docs)](https://platform.claude.com/docs/en/build-with-claude/batch-processing)
- [Effort (Claude docs)](https://platform.claude.com/docs/en/build-with-claude/effort)
- [Streaming (Claude docs)](https://platform.claude.com/docs/en/build-with-claude/streaming)
- [Token counting (Claude docs)](https://platform.claude.com/docs/en/build-with-claude/token-counting)

Back to [the lesson](README.md).
