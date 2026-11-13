# 011 · Cost and latency tuning

> Track: `ai-engineering` · Level: advanced · Time: ~30 min

## Why it matters (2 min)
Once a feature works, the next tickets are "it's too slow" and "why is the bill $40k?". There's a whole toolbox of levers (caching, batching, model choice, effort, output length, streaming), and each one trades something away. Picking the right lever for *your* traffic, proving with measurements that quality held, and explaining the trade-off to the business is where an engineer earns their keep. An assistant can suggest levers. It can't decide which trade-offs your product can afford.

## Core concepts (10 min)

**Measure first.** Log `usage` from every response (lesson 012) and compute **cost per completed task**, not per request. A cheaper model that needs two retries isn't cheaper.

**Levers, roughly in the order to try them:**

| Lever | Saves | Costs you | Use when |
|---|---|---|---|
| **Prompt caching** | Cached input billed at ~5% on Opus 5.5 ($0.20 vs $4/M); faster time to first token | 1.25× on the first write; prefix must be byte-identical; ≥512 tokens | Large shared prefix: system prompt, docs, tool definitions, long chats |
| Trim input / output | Linear in tokens | Engineering time | Bloated context, verbose answers (ask for brevity, set `max_tokens` sensibly) |
| **Batches API** | 50% on all tokens | Results within 24 h, usually < 1 h; not interactive | Evals, backfills, nightly classification |
| Lower `effort` | Thinking tokens and latency | Some quality on hard tasks | Simple tasks: classification, extraction, chat |
| **Model routing** | Up to ~40× (Haiku vs Opus) | Quality, *if* the eval says so | A task where the cheaper model passes your eval |
| Streaming | Nothing in cost; **perceived** latency | More complex client code | Anything a human watches |

**How prompt caching works.** The API caches the request *prefix* up to a `cache_control` breakpoint, in render order: `tools` → `system` → `messages`. Any byte change before the breakpoint is a cache miss for everything after it. So:
- Put stable content first (instructions, reference docs, tool definitions) and volatile content last (the user's question, retrieved chunks, timestamps).
- Put the breakpoint at the end of the **shared** part. If it's after the unique part, every request writes a new entry and nothing is ever read.
- Hunt for silent cache busters: a timestamp or request ID in the system prompt, unsorted JSON, a tool list that changes order. Check `usage.cache_read_input_tokens`. If it's 0 on repeat traffic, something in the prefix is changing.
- Entries expire after 5 minutes without a read (a 1-hour TTL costs 2× to write). A cache write only pays off if the prefix is read again soon.

**Route by evidence, not vibes.** "Use Haiku for simple stuff" is a hypothesis. Run the eval (lesson 008) on each candidate model, then pick the **cheapest model that clears the quality bar** for that task. Also try the strongest model at lower effort before building a multi-model cascade: it's often enough, and one model means one cache.

**Latency anatomy.**

```
total ≈ time to first token (queueing + prefill + thinking) + output_tokens / output speed
```

Output tokens usually dominate, so shorter answers are the biggest latency win. Caching cuts prefill. Streaming doesn't change the total, but the user starts reading at time to first token, which is what they experience. Independent calls can run in parallel. Report **p50 and p95/p99**: LLM latency has a long tail, and the average hides it.

## Hands-on (15–20 min)
Implement the TODOs in `exercise/tuning.py`:

1. `request_cost`: price real `usage`, including cache reads/writes and the batch discount.
2. `caching_savings`: when caching pays off and when it doesn't (one request; a prefix below the minimum).
3. `build_cached_request` and `find_cache_busters`: lay out a cache-friendly prompt and catch volatile prefixes.
4. `cheapest_passing_model`: eval-driven routing.
5. `estimate_latency` and `percentile`.

```bash
cd tracks/ai-engineering
uv run pytest 3-advanced/011-cost-and-latency-tuning
```

**Try it live (optional):** `uv run python 3-advanced/011-cost-and-latency-tuning/exercise/tuning.py` sends two requests sharing a large prefix and prints the cache write, then the cache read.

## Check yourself
1. Your system prompt starts with `Current time: {now}`. Caching is on, but `cache_read_input_tokens` is always 0. Why, and what's the fix?
2. Nightly, you classify 200k support tickets for a dashboard. Which two levers apply immediately?
3. A user complains the chat "takes 12 seconds to respond". The p50 total is 9 s, the time to first token is 1.1 s, and responses average 700 tokens. What do you change?

<details>
<summary>Answers</summary>

1. The timestamp changes the prefix bytes on every request, so each request writes a fresh cache entry and never reads one (you pay the 1.25× write premium for nothing). Move the time into the user message, after the breakpoint, or round it to the day if it must sit in the prefix.
2. The Batches API (50% off; nobody is waiting) and routing to the cheapest model that passes the classification eval, likely with low effort. Add caching for the shared instructions and examples.
3. Stream the response, so the user sees text after ~1 s. Then cut output length (ask for shorter answers, lower `max_tokens`) since output time dominates, and check p95 for tail problems. Measure quality before and after any model or effort change.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (cost per completed task, prompt caching, the Batches API, effort and output length, routing by evidence, latency and percentiles), each with a drill
- [Prompt caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching)
- [Batch processing](https://platform.claude.com/docs/en/build-with-claude/batch-processing)

## Next
→ [012 · LLMs in production](../012-llms-in-production/)
