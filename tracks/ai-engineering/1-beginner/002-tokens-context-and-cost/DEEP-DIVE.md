# 002 · Deep dive: Tokens, context and cost

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/budget.py` plus a test you add to `test_lesson.py`. Check it with `uv run pytest 1-beginner/002-tokens-context-and-cost` (run from `tracks/ai-engineering`). No API key needed: drills use fakes.

Contents:
1. [Tokens and how to count them](#1-tokens-and-how-to-count-them)
2. [Price and cost estimates](#2-price-and-cost-estimates)
3. [The context window](#3-the-context-window)
4. [The stateless trap](#4-the-stateless-trap)
5. [Keeping conversations inside a budget](#5-keeping-conversations-inside-a-budget)

---

## 1. Tokens and how to count them

### What a token is
A tokenizer splits text into pieces from a fixed vocabulary, typically common words, word fragments, punctuation and whitespace. In English prose a token averages roughly ¾ of a word (about 4 tokens per 3 words), while code, JSON, numbers, URLs and non-English text need more tokens per character. "Roughly ¾ of a word" is fine for a napkin estimate, never for a budget check.

Tokenizers are **model-specific**. Two models can count the same text differently, so always count with the model you'll actually call. Tokenizers from other vendors (for example OpenAI's `tiktoken`) give wrong numbers for Claude.

### Counting before you send
The `count_tokens` endpoint takes the same shape as a real request and returns the input size. It's free to call, though it has its own rate limits.

```python
n = client.messages.count_tokens(
    model="claude-opus-5-5",
    system=system,
    messages=messages,
    tools=tools,            # tool definitions count as input too
).input_tokens
```

Everything you send counts: the system prompt, every message, tool definitions, images and documents. A common surprise is a big tool list quietly adding thousands of tokens to every request.

### Counting after you send
Every response has `usage`. Log it on every call, with the model name and a feature tag:

| Field | Meaning |
|---|---|
| `input_tokens` | Input tokens billed at the normal rate |
| `output_tokens` | Everything generated, **thinking included** |
| `cache_creation_input_tokens` | Input written to the prompt cache (lesson 011) |
| `cache_read_input_tokens` | Input served from the cache |

With caching on, `input_tokens` is only the uncached part. Total input is the sum of the three input fields.

### Thinking tokens are output tokens
Current models reason before answering. On `claude-opus-5-5` you can't turn that off, and by default the returned thinking text is empty, but the reasoning still happens and is billed as output. The lever is `output_config={"effort": ...}` (lesson 003): lower effort means less thinking, fewer output tokens and lower latency.

**Drill:** add `make_counter(client, model)` to `exercise/budget.py`. It returns a function `count(messages) -> int` that calls `client.messages.count_tokens(model=model, messages=messages).input_tokens`. Write a fake client whose `messages.count_tokens(**kwargs)` returns `SimpleNamespace(input_tokens=...)` (use the test file's `words` helper to compute it), then check that `trim_history(history, 30, make_counter(fake, "claude-opus-5-5"))` gives the same result as passing `words` directly, and that the fake received the right `model`.

---

## 2. Price and cost estimates

### The formula
For one request:

```
cost = input_tokens  × input_price_per_token
     + output_tokens × output_price_per_token
```

The `PRICES` table in `budget.py` holds per-million rates, which is why `cost_usd` divides by 1,000,000. Treat those numbers as example data: prices change, and the only source of truth is the [pricing page](https://platform.claude.com/docs/en/about-claude/pricing). Keep prices in config, not scattered through code.

### What changes the bill besides the base rate

| Factor | Effect |
|---|---|
| Output vs input | Output costs several times more per token, so verbose answers and heavy thinking dominate many bills |
| Prompt caching | Cache reads are billed at a fraction of the input rate; cache writes cost a bit more than normal input (lesson 011) |
| Message Batches API | Asynchronous processing at a discount, for work that can wait |
| Long prompts on some models | Some models have a higher rate above a prompt-size threshold (the comment on `claude-haiku-5-5` in `PRICES` is an example) |
| Retries and fallbacks | Each attempt that generated tokens is billed |
| Effort | Higher effort means more thinking tokens |

Check the pricing page for the exact multipliers before you build them into a model.

### Estimating like an engineer
For a design doc you want three numbers, not one:

1. **Typical cost**: average input and output from real traffic or a pilot (this is `monthly_cost`).
2. **Worst case per request**: full input plus `max_tokens` of output. This bounds a single runaway call.
3. **Growth**: how input grows with conversation length or document size (section 4).

Then compare across models. The same workload can differ by an order of magnitude between model tiers, and the cheapest model that passes your evals wins (lesson 008).

### Gotchas
- Floats are fine for estimates. For anything you invoice, use integer micro-dollars or `decimal.Decimal`.
- Average token counts hide long tails. Use p95 input size when you size limits, not the mean.

**Drill:** add `worst_case_cost(model, input_tokens, max_tokens) -> float` (the cost if the model uses its whole output cap) and `check_budget(model, input_tokens, max_tokens, limit_usd)`, which raises `ValueError` when the worst case exceeds `limit_usd`. Both should reuse `cost_usd`. Test that 1,000 input tokens with `max_tokens=16000` on `claude-opus-5-5` gives the same number as `cost_usd(model, 1000, 16000)`, and that a tiny limit raises.

---

## 3. The context window

### What it limits
The context window is the most tokens one request can involve: everything you send plus what the model generates. If the input alone is too big, the API rejects the request. If generation runs into the limit, the response ends early (the SDK's stop reasons include `model_context_window_exceeded`). The exact rules for how `max_tokens` interacts with the window have changed across model generations, so read the [context windows page](https://platform.claude.com/docs/en/build-with-claude/context-windows) for your model.

You can look up a model's limits at runtime instead of hard-coding them: `client.models.retrieve("claude-opus-5-5")` returns `max_input_tokens` (the context window) and `max_tokens` (the output cap).

### Bigger isn't free
A 1M-token window is a capability, not a target:

| Cost of a full window | Why |
|---|---|
| Money | You pay for every input token on every request |
| Latency | Time to first token grows with input size |
| Quality | Burying the relevant paragraph in a huge prompt can make it harder for the model to use well. Sending the right 5k tokens usually beats sending 500k |
| Rate limits | Limits are counted in tokens per minute, so huge prompts eat your quota |

### Budgeting the window
Split the window into reserved parts, like memory in an embedded system:

```
| system + tools | retrieved docs | history | new message | reserved for output |
     fixed          capped           trimmed      as is          max_tokens
```

Size each part on purpose. The output reserve is what `trim_history`'s `max_tokens` argument stands for: the budget for *input* after you've set aside room for the answer.

**Drill:** add `input_budget(window: int, max_output: int, fixed: int) -> int` that returns how many tokens are left for history after reserving `max_output` for the answer and `fixed` for the system prompt and tools. Raise `ValueError` if the result would be zero or negative. Test a normal case and the error case, then use it in a test that feeds `input_budget(...)` straight into `trim_history`.

---

## 4. The stateless trap

### The math
Say every message has the same size `s` and a chat has `n` messages, alternating user and assistant, with `n = 2k`. The request that produces assistant message `i` (an odd index) resends the `i` messages before it. Total input:

```
s × (1 + 3 + 5 + ... + (2k − 1)) = s × k²
```

The sum of the first `k` odd numbers is `k²`. So a 40-message chat (`k = 20`) bills `400·s` input tokens, and a 20-message chat (`k = 10`) bills `100·s`. Double the length, four times the input. That's what `test_conversation_input_tokens_grows_quadratically` checks.

Output tokens grow only linearly (each reply is generated once), so in long chats input soon dominates the bill even though it's cheaper per token.

### Where it bites
- Chat products with long sessions.
- Agents (lesson 009): every tool call is a turn, and tool results can be large. A 50-step agent loop resends the growing transcript 50 times.
- "Just add the whole document to every turn" designs.

### Mitigations

| Technique | Cuts | Trade-off |
|---|---|---|
| Trim old turns | Input size | Model forgets early facts |
| Summarize old turns | Input size | Extra call; summaries lose detail |
| Prompt caching | Price of the repeated prefix | Only works if the prefix is byte-identical; see section 5 |
| Retrieval (lesson 007) | Sends only relevant past text | More moving parts |
| Server-side compaction | Lets the API summarize old context for you | Beta; read the docs before relying on it |

**Drill:** add `uniform_chat_input(n_messages: int, size: int) -> int`, a closed-form version of `conversation_input_tokens` for chats where every message has the same size. Use the `k²` formula (and work out the odd-`n` case: the last message is a user message that triggers no request). Add a parametrized test checking it matches `conversation_input_tokens([size] * n)` for `n` from 0 to 12.

---

## 5. Keeping conversations inside a budget

### What `trim_history` guarantees
- The result fits the budget (by the `count` you pass in).
- It starts with a `user` message, as the API requires.
- It keeps the newest message, and raises if even that can't fit.
- It doesn't mutate the caller's list.

Passing `count` as a function is deliberate. Tests use a word counter; production can use `count_tokens` (with caching of results, since calling it once per trim step adds latency and counts against its own rate limit).

### Better strategies than "drop the oldest"

| Strategy | Keeps | Cost |
|---|---|---|
| Drop oldest (this lesson) | Recent context | The goal and early facts get lost |
| Pin the first message | The original task | Pinned message eats budget |
| Summarize the dropped part | A compressed record of everything | One extra model call each time you summarize |
| Facts in the system prompt | Durable facts (name, plan, preferences) | You decide what is a fact |

Real systems combine them: pin the task, keep the last N turns verbatim, and keep a running summary of the middle.

### Trimming vs prompt caching
Prompt caching discounts a repeated **prefix**. Trimming from the front changes the prefix on every turn, so nothing after the trimmed point stays cached. If you trim, do it in large steps (for example cut back to half the budget whenever you exceed it) rather than one message at a time. You lose the cache once per step instead of on every turn.

### Gotchas
- Never split a `tool_use` from its `tool_result` (lesson 005). A trimmed history that starts with a user message full of `tool_result` blocks, with the matching `tool_use` gone, is rejected by the API.
- Counting with a function that's slow or rate-limited inside a `while` loop is a latency trap. Count each message once and keep a running total.

**Drill:** add `trim_history_pinned(messages, max_tokens, count)`. It always keeps `messages[0]` (the original task), then drops messages from index 1 onward until the total fits and the message right after the pinned one is an `assistant` message (so roles still alternate), or only the newest message is left after the pin. Raise `ValueError` if the pinned message plus the newest message can't fit. Test it with the `msg` and `words` helpers: a long history where the first user message survives and the middle is dropped.

---

## Further reading
- [Token counting](https://platform.claude.com/docs/en/build-with-claude/token-counting)
- [Pricing](https://platform.claude.com/docs/en/about-claude/pricing)
- [Context windows](https://platform.claude.com/docs/en/build-with-claude/context-windows)
- [Prompt caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching)
- [Effort](https://platform.claude.com/docs/en/build-with-claude/effort)
- [Rate limits](https://platform.claude.com/docs/en/api/rate-limits)

Back to [the lesson](README.md).
