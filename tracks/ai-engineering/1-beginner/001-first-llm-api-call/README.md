# 001 · First LLM API call

> Track: `ai-engineering` · Level: beginner · Time: ~25 min

## Why it matters (2 min)
Every AI feature, from a chatbot to an agent, comes down to HTTP requests to a model API. If you know exactly what goes into a request and what comes back, you can debug, test and cost-control these features like any other backend dependency. Treating the model as a black box is how teams end up with flaky, expensive features nobody can explain.

## Core concepts (8–10 min)

**The request** is a JSON body sent to `POST /v1/messages`:

```python
client.messages.create(
    model="claude-opus-5-5",       # which model
    max_tokens=1024,               # hard cap on output length
    system="You are terse.",       # optional instructions that apply to the whole conversation
    messages=[                     # the conversation so far, alternating user / assistant
        {"role": "user", "content": "What is the capital of France?"},
    ],
)
```

The API is **stateless**: it remembers nothing between calls. To continue a conversation, you send the whole history again every time. That one fact explains most of what you'll learn about cost and context in lesson 002.

**The response** is a message object. Its important fields:

| Field | Meaning |
|---|---|
| `content` | A **list** of blocks. Each has a `type`: `"text"`, `"thinking"`, `"tool_use"`, ... |
| `stop_reason` | Why generation stopped: `"end_turn"` (finished), `"max_tokens"` (cut off), `"tool_use"`, `"refusal"` |
| `usage` | `input_tokens` and `output_tokens`, which is what you're billed for |

Two common mistakes:
1. Reading `response.content[0].text` blindly. The first block might be a `thinking` block (current models think before answering), and a long answer may be split over several text blocks. Loop over the blocks and keep the ones with `type == "text"`.
2. Ignoring `stop_reason`. `"max_tokens"` means the answer is **truncated**; `"refusal"` means the model's safety system declined and `content` may be empty. Production code checks this first, the way you'd check an HTTP status code.

**Refusal fallback.** You can ask the API to automatically retry a declined request on another suitable model by sending `fallbacks="default"` with the beta header `server-side-fallback-2026-07-01` (through `client.beta.messages.create`). It's cheap insurance, and this lesson's exercise turns it on.

**Testing without the network.** Your code takes the `client` as a parameter (dependency injection), so the tests can pass in a fake client that records the request and returns a canned response. That's how you test any third-party API.

## Hands-on (10–15 min)
Open `exercise/ask.py` and implement the three TODOs:

1. `build_request(question, system=None)` returns the keyword arguments for the API call.
2. `extract_text(response)` returns the answer text, and raises `RefusalError` or `TruncatedError` on the bad stop reasons.
3. `ask(client, question, system=None)` puts it together.

```bash
cd tracks/ai-engineering
uv run pytest 1-beginner/001-first-llm-api-call
```

Done = all tests pass.

**Try it live (optional, needs `ANTHROPIC_API_KEY` in `.env`):**

```bash
uv run python 1-beginner/001-first-llm-api-call/exercise/ask.py "Explain idempotency in one sentence"
```

## Check yourself
1. You send question A, get an answer, then send question B as a fresh request. Does the model know about A?
2. Why is `response.content[0].text` fragile?
3. Your summarizer sometimes returns half-sentences. What field would you check first?

<details>
<summary>Answers</summary>

1. No. The API is stateless; you must include A and its answer in `messages` yourself.
2. The first block may be a `thinking` (or other non-text) block, and text can be spread over several blocks.
3. `stop_reason`. If it's `"max_tokens"`, raise `max_tokens` or ask for shorter output.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (the request, statelessness, response content blocks, stop reasons, refusal fallback, testing without the network), each with a drill
- [Messages API reference](https://platform.claude.com/docs/en/api/messages)
- [Refusals and fallback](https://platform.claude.com/docs/en/build-with-claude/refusals-and-fallback)

## Next
→ [002 · Tokens, context and cost](../002-tokens-context-and-cost/)
