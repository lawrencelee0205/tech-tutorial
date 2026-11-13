# 009 · Agent loops

> Track: `ai-engineering` · Level: advanced · Time: ~30 min

## Why it matters (2 min)
An agent is a model in a loop: it decides which tool to call, sees the result, and decides again until the job is done. That autonomy is what makes agents useful, and also what makes them expensive, slow and occasionally stuck calling the same tool forever. Deciding when a task deserves an agent at all, what the loop's limits are, and what happens when they're hit is system design, and a human has to own it.

## Core concepts (10 min)

**The loop** extends lesson 005's single round-trip:

```python
messages = [user_task]
for _ in range(max_iterations):                        # hard cap: never `while True`
    response = client.messages.create(..., tools=tools, messages=messages)
    track(response.usage)                              # cost grows every turn (lesson 002)
    if response.stop_reason != "tool_use":
        return response                                # end_turn, or refusal / max_tokens to handle
    messages.append({"role": "assistant", "content": response.content})
    messages.append({"role": "user", "content": [run(b) for b in tool_use_blocks]})
return "gave up"                                       # a result your caller must handle
```

**Do you need an agent?** Use one only when the steps can't be known in advance. If you can write the steps down (extract, then classify, then store), a fixed **workflow** of single calls is cheaper, faster, easier to test and easier to debug. Check four things: is the task complex, is the outcome valuable enough to pay for, can the model actually do it, and can errors be caught and recovered from.

**Guards every production loop needs:**

| Guard | Failure it prevents |
|---|---|
| Max iterations | Infinite loops and runaway bills |
| Repeated-call (stuck) detection | The model retrying the same failing call over and over |
| Tool errors as `is_error` results | One bad call crashing the whole task; the model can usually adapt |
| Truncated tool output | A 5 MB log filling the context window (and the bill) |
| Token / cost accounting per run | Not knowing that one task cost $4 |
| Explicit final status | Callers treating "gave up" as success |

**Context grows every turn.** Each iteration resends the whole history, tool results included, so a 20-step run pays for step 1's output 20 times. Prompt caching (lesson 011) and trimming old tool results (the API's *context editing* feature) are the standard fixes for long runs.

**Status codes are the contract.** `"done"`, `"max_iterations"`, `"stuck"`, `"refusal"` and `"max_tokens"` each need a different response from the caller: show the answer, escalate to a human, retry with a bigger budget, or alert. Don't collapse them into one string.

**Beyond the hand-written loop.** The SDK's tool runner (`client.beta.messages.tool_runner`) runs this loop for you, with hooks for approval and error handling. Managed Agents runs it on Anthropic's side, in a hosted sandbox. Server tools such as web search can also return `stop_reason="pause_turn"` mid-loop. Write the loop by hand once and you'll understand what all of these are doing.

## Hands-on (15–20 min)
Implement the TODOs in `exercise/agent.py`:

1. `truncate` and `execute_tool`: bounded output, errors as data.
2. `run_agent`: the loop, with token accounting, one user message holding every result, stuck detection, an iteration cap and a final status.

```bash
cd tracks/ai-engineering
uv run pytest 3-advanced/009-agent-loops
```

The tests drive your loop with a scripted fake client, the same technique you'd use to test an agent in CI without spending money.

**Try it live (optional):** `uv run python 3-advanced/009-agent-loops/exercise/agent.py` gives you a small on-call agent over two fake services.

## Check yourself
1. Your agent occasionally runs 40 iterations and costs $3 for a task that normally takes 4. What do you add first, and what do you look at?
2. Why count repeated identical calls instead of just relying on `max_iterations`?
3. A product manager wants an "agent" that summarises each new support ticket and tags it. Agent or workflow?

<details>
<summary>Answers</summary>

1. A lower iteration cap plus per-run cost logging and alerting, so the damage is bounded. Then read the transcripts of the long runs: usually a tool returns an unhelpful error, a result is too big, or the task is ambiguous. Fix the tool or prompt, and add the case to your eval set.
2. A stuck loop is obvious after 3 identical calls. Waiting for the cap wastes the remaining iterations (money and latency) and gives a less useful status. "Stuck" points straight at the tool/model interaction that's failing.
3. A workflow. The steps are fixed (summarise, then tag), so two single calls (or one with structured output) are cheaper, faster and easier to evaluate than an open-ended loop.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (the loop and message protocol, agent or workflow, guards, context growth, status codes, beyond the hand-written loop), each with a drill
- [Building effective agents (Anthropic)](https://www.anthropic.com/engineering/building-effective-agents)
- [Tool use: the agentic loop](https://platform.claude.com/docs/en/agents-and-tools/tool-use/overview)

## Next
→ [010 · Guardrails and safety](../010-guardrails-and-safety/)
