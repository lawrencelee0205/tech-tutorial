# 002 · Tokens, context and cost

> Track: `ai-engineering` · Level: beginner · Time: ~25 min

## Why it matters (2 min)
LLM features are billed per token, in both directions. A feature that looks cheap in a demo can cost thousands a month at real traffic, or quietly get slower and pricier as conversations grow. Estimating cost up front and capping context is ordinary capacity planning, the same as sizing a database, and it's a decision a person has to own.

## Core concepts (8–10 min)

**Tokens.** Models read and write *tokens*: chunks of text, roughly ¾ of an English word on average, more for code and non-English text. Don't guess: the API has a free endpoint that counts exactly:

```python
client.messages.count_tokens(model="claude-opus-5-5", messages=messages).input_tokens
```

Each response also reports `usage.input_tokens` and `usage.output_tokens`. Log them.

**Price.** You pay per million tokens, and **output costs about 5× input**:

| Model | Input $/1M | Output $/1M | Typical use |
|---|---|---|---|
| `claude-opus-5-5` | 4.00 | 20.00 | Hard reasoning, agents, coding |
| `claude-sonnet-5-5` | 2.00 | 10.00 | Everyday work, balanced |
| `claude-haiku-5-5` | 0.10 | 0.50 | High volume, simple tasks |

(Prices as of late 2026. Always check the live pricing page.)

**Context window.** The maximum tokens a request can hold (input + output). Current models allow 1M, but bigger isn't free: every token you send costs money and adds latency.

**The stateless trap.** Because the API remembers nothing (lesson 001), a chat app resends the full history on every turn. Turn 20 pays for turns 1–19 again. Total input cost grows roughly with the **square** of the conversation length:

```
turn:          1    2      3        4 ...
tokens sent:  [u1] [u1 a1 u2] [u1 a1 u2 a2 u3] ...
```

Common fixes: trim old messages (this exercise), summarize old turns, or use **prompt caching** so repeated prefixes are billed at a fraction of the price (covered in lesson 011).

## Hands-on (10–15 min)
Implement the TODOs in `exercise/budget.py`:

1. `cost_usd`: cost of one request.
2. `monthly_cost`: the back-of-envelope number you'd put in a design doc.
3. `conversation_input_tokens`: shows the quadratic growth.
4. `trim_history`: drop old messages to fit a budget, keeping the history valid (starts with `user`).

```bash
cd tracks/ai-engineering
uv run pytest 1-beginner/002-tokens-context-and-cost
```

**Try it live (optional):** `uv run python 1-beginner/002-tokens-context-and-cost/exercise/budget.py` counts real tokens for a prompt.

## Check yourself
1. A support bot handles 5,000 chats/day, each ~3,000 input and ~400 output tokens. Roughly what does it cost per month on Sonnet 5.5? On Haiku 5.5?
2. Why does a 40-turn chat cost much more than twice a 20-turn chat?
3. Trimming the oldest messages is simple. What's the downside, and what's one alternative?

<details>
<summary>Answers</summary>

1. Per chat on Sonnet: 3000×2/1M + 400×10/1M = $0.006 + $0.004 = $0.010; ×5000×30 ≈ **$1,500/month**. On Haiku: $0.0003 + $0.0002 = $0.0005; ≈ **$75/month**. Model choice is a 20× cost lever, if quality holds (that's what evals are for, lesson 008).
2. Each turn resends all previous turns, so total input ≈ n²/2 message-sizes. Doubling n roughly quadruples it.
3. The model forgets early facts (the user's name, the original goal). Alternatives: summarize old turns into one message, pin important facts in the system prompt, or retrieve relevant past messages (RAG, lesson 007).

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (tokens and counting, price, the context window, the stateless trap, trimming history), each with a drill
- [Token counting](https://platform.claude.com/docs/en/build-with-claude/token-counting)
- [Pricing](https://platform.claude.com/docs/en/about-claude/pricing)

## Next
→ [003 · Prompt design](../003-prompt-design/)
