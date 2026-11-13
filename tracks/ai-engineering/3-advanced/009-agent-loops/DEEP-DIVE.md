# 009 · Deep dive: Agent loops

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/agent.py` you can check with `uv run pytest 3-advanced/009-agent-loops` (run from `tracks/ai-engineering`). Put your new tests in a `test_drills.py` next to `test_lesson.py`: the shared `load` fixture works there too, and you can copy the `ScriptedClient`, `response`, `text` and `tool_use` helpers from `test_lesson.py`. No API key is needed. Run drills without `--solution`, since the reference solution doesn't have your extensions.

Contents:
1. [The loop and its message protocol](#1-the-loop-and-its-message-protocol)
2. [Agent or workflow?](#2-agent-or-workflow)
3. [Guards: caps, stuck detection, errors and budgets](#3-guards-caps-stuck-detection-errors-and-budgets)
4. [Context grows every turn](#4-context-grows-every-turn)
5. [Status codes are the contract](#5-status-codes-are-the-contract)
6. [Beyond the hand-written loop](#6-beyond-the-hand-written-loop)

---

## 1. The loop and its message protocol

### The shape of one iteration
Each turn of the loop is one `messages.create` call. The conversation alternates roles, and tool calls and results are paired by ID:

```
user       "Which services are unhealthy?"
assistant  [text "Checking.", tool_use id=a get_service{name: checkout}, tool_use id=b get_service{name: search}]
user       [tool_result tool_use_id=a ..., tool_result tool_use_id=b ...]
assistant  [text "checkout is above 1%."]          stop_reason = "end_turn"
```

Rules the API enforces or relies on:
- **Append the assistant's full `response.content`**, not just its text. The `tool_use` blocks must be there for the results to refer to, and any `thinking` blocks must be passed back unchanged.
- **Every `tool_use` gets exactly one `tool_result`** with the matching `tool_use_id`, in the next user message.
- **All results for one assistant turn go in one user message.** Splitting them across several messages works, but teaches the model to stop making parallel calls. The lesson's test checks this.
- **Errors are results too.** A failed tool returns a `tool_result` with `"is_error": True` and a useful message. Dropping it breaks the pairing.

### Stop reasons you must handle

| `stop_reason` | Meaning | Loop action |
|---|---|---|
| `tool_use` | The model wants tools run | Run them, append results, loop |
| `end_turn` | Finished | Return `"done"` |
| `max_tokens` | Output hit `max_tokens` mid-response | Return it as a status; maybe retry with a larger budget |
| `refusal` | The model declined | Return it as a status; never retry blindly |
| `pause_turn` | A *server* tool loop (web search, code execution) paused a long turn | Append the assistant content as-is and call again, with no new user message |
| `stop_sequence` | A stop sequence you set matched | Depends on why you set it |

`pause_turn` only appears when you use server tools, which the lesson's loop doesn't. It's still worth handling: a loop that treats it as "done" returns a half-finished answer.

### Parallel execution
When a turn has several `tool_use` blocks, they're independent by construction (the model asked for them together), so you can run them concurrently with a thread pool or `asyncio.gather`. Keep the results in the same order as the calls, so logs and tests stay deterministic.

**Drill:** handle `pause_turn` in `run_agent`: append `{"role": "assistant", "content": response.content}` and loop again *without* adding a user message or running tools. Test with a `ScriptedClient` that returns `response([text("Searching...")], "pause_turn")` then `response([text("Done.")])`: expect status `"done"`, 2 iterations, and the second request's message roles `["user", "assistant"]`.

---

## 2. Agent or workflow?

### The spectrum
Anthropic's "Building effective agents" separates **workflows** (your code decides the steps; the model fills them in) from **agents** (the model decides the steps). Between them sit a few common patterns:

| Pattern | Who decides the next step | Example |
|---|---|---|
| Single call | Nobody; one step | Classify a ticket |
| Prompt chain | Your code, fixed order | Summarize, then tag, then draft a reply |
| Routing | Your code, from a classifier's output | Billing questions to one prompt, technical ones to another |
| Parallelization | Your code: same input to several calls, merge results | Three reviewers vote |
| Orchestrator-workers | A model splits the task; workers do parts | Research across several sources |
| Agent loop | The model, every turn | On-call investigation across unknown services |

### The four questions
From the lesson: is the task complex enough that you can't write the steps down, is the outcome valuable enough to pay for many calls, can the model actually do it, and can errors be caught and recovered from? A "no" to any one means a simpler pattern.

### Why workflows win when they fit
- **Cost and latency are bounded.** Two calls are always two calls.
- **Each step can be evaluated alone** (lesson 008). An agent's failure can be anywhere in a 15-step transcript.
- **Each step can use a different model or effort level** (lesson 011).
- **Failures are local.** A bad tag doesn't derail the summary.

A good pattern in practice: start with a workflow, look at the cases it can't handle, and use an agent loop only for that slice.

**Drill:** write a workflow `triage_ticket(client, ticket: str) -> dict` in `exercise/agent.py`: one call that summarizes the ticket in one sentence, then a second call that picks a tag from `["billing", "bug", "other"]` given the summary. Return `{"summary": ..., "tag": ...}` and raise `ValueError` if the tag isn't in the list. Test with a `ScriptedClient` playing two text responses: assert exactly 2 calls, that neither request has a `tools` key, and that the second request's content includes the first response's text.

---

## 3. Guards: caps, stuck detection, errors and budgets

### Iteration cap
`for _ in range(max_iterations)` makes the worst case finite. Pick the cap from data: look at how many iterations successful runs take (say p95 is 6) and set the cap a bit above that. A cap of 100 is barely a cap.

### Stuck detection
`call_key` builds `name + canonical JSON of the input`, and `run_agent` counts how often each key appears. Details that matter:
- **Canonical JSON** (`sort_keys=True`): `{"a": 1, "b": 2}` and `{"b": 2, "a": 1}` are the same call.
- **Total count, not consecutive.** The model may alternate between two failing calls (A, B, A, B). A consecutive-only check misses that pattern.
- **Stop before running it again.** If the call has side effects, the fourth identical attempt is the one you most want to prevent.

Not every repeat is a bug. Polling a job status is legitimately repetitive. Exempt such tools, or include something that changes (a cursor, an attempt number) in their input.

### Tool errors as data
`execute_tool` turns three failures into `is_error` results: an unknown tool name, an exception in the tool, and (implicitly) bad arguments that raise `TypeError`. The model usually recovers, by fixing the argument or trying another tool, if the message tells it what went wrong:

| Bad error message | Better |
|---|---|
| `Error: KeyError: 'chekout'` | `Error: no service named 'chekout'. Known services: checkout, search` |
| `Error: 500` | `Error: metrics backend timed out after 5s; try a shorter time range` |

Don't put stack traces or secrets in tool results. They go into the model's context and possibly into logs.

### Truncation
`truncate` keeps the first `limit` characters and says how much it dropped, so the model knows the output was cut. Better still is to design tools that return less: a `limit` parameter, pagination, or a summary mode. Cutting at character 2000 can split a JSON document into something unparseable, which is fine for the model to read but not for your code.

### Budgets
`AgentResult` sums `input_tokens` and `output_tokens`. Turn that into a guard: stop when a run exceeds a token budget, the same way `max_iterations` caps calls. Iterations are a proxy; tokens are what you pay for.

The API also has a **task budget** (beta, header `task-budgets-2026-03-13`, set in `output_config`): you tell the model its token budget for the whole task so it can pace itself and finish gracefully. That's advisory, for the model. Your own budget check is the hard limit.

**Drill:** add `max_total_tokens: int | None = None` to `run_agent`. After each response is counted, if `input_tokens + output_tokens` exceeds it, return with status `"budget"` (don't run the requested tools). Test with a `NeverDoneClient`-style fake where each response uses `(100, 20)` tokens: `max_total_tokens=300` should stop after 3 iterations with status `"budget"`.

---

## 4. Context grows every turn

### The arithmetic
Every request resends the whole history. If each iteration adds roughly `t` tokens (the assistant turn plus tool results), call `i` sends about `base + i × t` input tokens, and an `n`-step run sends about `n × base + t × n²/2` in total. Input cost grows with the *square* of the number of steps. A 20-step run pays for step 1's tool output 19 more times.

### The levers

| Lever | How | Trade-off |
|---|---|---|
| Smaller tool results | Tools return summaries, `limit`s, IDs instead of blobs | Engineering time; the model may need a second call for detail |
| Truncation | `truncate` | Information loss, visible to the model |
| Prompt caching | Cache the stable prefix (tools, system) and the growing conversation | Repeated history is billed at the cache-read rate instead of full price (lesson 011) |
| Context editing (beta) | `context_management={"edits": [{"type": "clear_tool_uses_20250919"}]}` with beta `context-management-2025-06-27` on `client.beta.messages.create` | The API clears old tool results server-side; the model loses them |
| Compaction (beta) | Beta `compact-2026-01-12`; the API summarizes earlier context near a threshold | Summaries lose detail; you must append the full `response.content` so compaction blocks survive |
| Sub-agents | A worker does the reading in its own context and returns a short answer | More moving parts; more calls |

### Caching an agent loop
Tools render first, then the system prompt, then messages, so a stable tool list plus a stable system prompt is a cacheable prefix on every call. For the growing conversation, the simplest option is top-level automatic caching: add `"cache_control": {"type": "ephemeral"}` to the request, and the breakpoint moves forward with the conversation. Two things silently break it: a tool list whose order changes between calls, and anything per-request (a timestamp) in the system prompt.

### Don't rewrite history yourself
It's tempting to shrink old tool results in your own `messages` list. Be careful: any change to an earlier turn changes the prefix, so the cache misses from that point on. On newer models, editing earlier turns also interacts with thinking blocks (Anthropic calls this "preserved thinking"; see the docs). The server-side features above exist so you don't have to edit history by hand. If you must, change it rarely and in big steps, not every turn.

**Drill:** add a `cache: bool = False` parameter to `run_agent` that adds `"cache_control": {"type": "ephemeral"}` to every request. Test that the first request has it when `cache=True` and that `test_agent_multi_step_run` is unaffected. Then, in a second test, use the `client.calls` snapshots to compute `len(json.dumps(call["messages"], default=str))` for each call of a 3-step run, and assert it strictly increases: that's the growth you're paying for.

---

## 5. Status codes are the contract

### One status, one response
The caller of `run_agent` has to decide what to do next, and each status calls for something different:

| Status | Usually means | Caller response |
|---|---|---|
| `done` | Finished normally | Show the answer (after output checks, lesson 010) |
| `max_iterations` | Task too big or ambiguous, or a tool unhelpful | Escalate to a human; log the transcript |
| `stuck` | A tool/model interaction is failing the same way | Alert the tool's owner; add the case to evals |
| `refusal` | The model declined | Show a neutral message; don't retry the same request |
| `max_tokens` | Output was cut off | Retry once with a larger `max_tokens`, or stream |
| `budget` (your drill) | Cost limit hit | Escalate; check whether the limit is too low |

Collapsing these into one "failed" string throws away the information needed to choose. Returning a plain string ("gave up") instead of a status is worse: callers will eventually treat it as an answer.

### What to record per run
`AgentResult` holds status, final text, iterations, tool names and tokens. In production, also keep the transcript (with PII handling, lesson 010), the request IDs of every call, and the wall-clock time. Long or failed runs are your best source of new eval cases.

### Testing agents without a model
The lesson's tests use `ScriptedClient`, which plays back canned responses and snapshots every request (deep-copied, so later mutation of `messages` doesn't rewrite history in the test). This lets you test the loop's *logic* exhaustively and for free: every status, every guard, the exact message shapes. Model *behavior* belongs in evals, not unit tests.

**Drill:** add `next_action(result: AgentResult) -> str` returning `"show"`, `"escalate"`, `"retry_larger"` or `"alert"` following the table above (map `stuck` to `"alert"`, `max_iterations` and `refusal` to `"escalate"`, `max_tokens` to `"retry_larger"`). Raise `ValueError` for an unknown status, so a new status can't fall through silently. Write a parametrized test over every status, plus one for `"something_new"`.

---

## 6. Beyond the hand-written loop

### The SDK's tool runner (beta)
The Python SDK can run this loop for you. You define tools as typed functions, and the decorator builds the JSON schema from the signature and docstring:

```python
import json

import anthropic
from anthropic import beta_tool

client = anthropic.Anthropic()
services = {"checkout": {"owner": "team-payments", "error_rate": 0.042}}

@beta_tool
def get_service(name: str) -> str:
    """Get the owner and current error rate of one service.

    Args:
        name: The service name, e.g. "checkout".
    """
    return json.dumps(services[name])

runner = client.beta.messages.tool_runner(
    model="claude-opus-5-5",
    max_tokens=16000,
    tools=[get_service],
    messages=[{"role": "user", "content": "Is checkout healthy?"}],
)
for message in runner:          # one message per model call
    print(message.stop_reason)
```

It handles tool execution, result pairing and (from `anthropic` 1.1.0) resuming `pause_turn`. You still own the guards that are policy: approval for side effects, cost limits, and what each final status means.

### Managed Agents (beta)
Managed Agents runs the loop on Anthropic's side, with a hosted sandbox where tools like bash and file operations execute. You define an agent configuration once and start sessions against it. It suits long-running agents that need a workspace. It also moves the loop, and some of its guards, out of your code, so read its docs on permissions and budgets before relying on it.

### Server tools
Web search, web fetch and code execution run on Anthropic's infrastructure inside a single API call. Their results arrive as content blocks in the same response, there's no `tool_result` for you to send, and long turns can end with `pause_turn` (section 1).

### Which to use

| You need | Use |
|---|---|
| Full control, no beta dependency, unusual control flow | The hand-written loop from this lesson |
| Your own tools, standard loop | The tool runner |
| A hosted workspace and long sessions | Managed Agents |

**Drill:** write `tool_from_function(fn, description: str) -> dict` that builds a tool definition like the live demo's `tool()` helper, using `inspect.signature(fn)`: every parameter becomes a `{"type": "string"}` property, all parameters without defaults are `required`, and the schema sets `"additionalProperties": False` and `"strict": True` on the tool. Test it on a local `def get_service(name): ...` and a `def search(query, limit="10"): ...` (only `query` required). That's a small version of what `@beta_tool` does for you.

---

## Further reading
- [Building effective agents (Anthropic)](https://www.anthropic.com/engineering/building-effective-agents)
- [Tool use overview (Claude docs)](https://platform.claude.com/docs/en/agents-and-tools/tool-use/overview)
- [Implement tool use (Claude docs)](https://platform.claude.com/docs/en/agents-and-tools/tool-use/implement-tool-use)
- [Handling stop reasons (Claude docs)](https://platform.claude.com/docs/en/build-with-claude/handling-stop-reasons)
- [Context editing (Claude docs)](https://platform.claude.com/docs/en/build-with-claude/context-editing)
- [Compaction (Claude docs)](https://platform.claude.com/docs/en/build-with-claude/compaction)
- [Managed Agents overview (Claude docs)](https://platform.claude.com/docs/en/managed-agents/overview)

Back to [the lesson](README.md).
