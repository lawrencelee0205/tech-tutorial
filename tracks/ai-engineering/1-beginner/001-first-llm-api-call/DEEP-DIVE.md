# 001 · Deep dive: First LLM API call

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/ask.py` plus a test you add to `test_lesson.py`. Check it with `uv run pytest 1-beginner/001-first-llm-api-call` (run from `tracks/ai-engineering`). Drill code lives only in `exercise/`, so don't expect `--solution` to pass your new tests.

Contents:
1. [The request](#1-the-request)
2. [A stateless API](#2-a-stateless-api)
3. [The response and its content blocks](#3-the-response-and-its-content-blocks)
4. [Stop reasons](#4-stop-reasons)
5. [Refusals and server-side fallback](#5-refusals-and-server-side-fallback)
6. [Testing without the network](#6-testing-without-the-network)

---

## 1. The request

### What actually goes over the wire
`client.messages.create(...)` is a thin wrapper around one HTTP call: `POST https://api.anthropic.com/v1/messages` with a JSON body. The SDK adds the headers for you: your credential, `anthropic-version` (the API version your SDK release targets) and, for beta features, `anthropic-beta`. That is why `ask.py` calls `client.beta.messages.create(..., betas=[FALLBACK_BETA])`: the `betas` list becomes the `anthropic-beta` header.

| Field | Required | Notes |
|---|---|---|
| `model` | yes | An exact model ID such as `claude-opus-5-5`. Pin it in one constant (`MODEL`), never scattered string literals. |
| `max_tokens` | yes | A hard cap on **output** tokens, thinking included. It is a ceiling, not a target: you pay for what is generated, not for the cap. |
| `messages` | yes | The conversation, oldest first. The first message must be `user`. |
| `system` | no | Instructions for the whole conversation. A string, or a list of text blocks (needed later for prompt caching). |
| `stop_sequences` | no | Strings that end generation early. The response then has `stop_reason == "stop_sequence"`. |
| `output_config` | no | Holds `effort` (lesson 003) and `format` (lesson 004). |

### Content: string or blocks
A message's `content` can be a plain string or a list of typed blocks. These two are equivalent:

```python
{"role": "user", "content": "What is DNS?"}
{"role": "user", "content": [{"type": "text", "text": "What is DNS?"}]}
```

You need the list form as soon as a message holds more than text: images, documents, `tool_result` blocks (lesson 005), or blocks with `cache_control`.

### The client: timeouts and retries
`anthropic.Anthropic()` reads its credential from the environment (`ANTHROPIC_API_KEY` is the usual one). Never hard-code a key. Two defaults matter in production:

- **Retries.** The SDK retries connection errors, 408, 409, 429 and 5xx responses with exponential backoff, 2 times by default. Change it with `Anthropic(max_retries=...)`.
- **Timeout.** The default is 10 minutes, which suits long generations but is far too long for a user-facing endpoint. Set your own, per client or per call:

```python
client = anthropic.Anthropic(timeout=30.0, max_retries=3)
client.with_options(timeout=5.0).messages.create(...)  # one call only
```

A timeout is retried too, so the worst-case wall-clock time is roughly `timeout × (max_retries + 1)`.

HTTP failures raise typed exceptions. Catch the specific ones first:

```python
try:
    answer = ask(client, question)
except anthropic.RateLimitError:          # 429, after the SDK's own retries
    ...
except anthropic.BadRequestError as e:    # 400: your request is wrong; retrying won't help
    ...
except anthropic.APIStatusError as e:     # any other non-2xx; e.status_code tells you which
    ...
except anthropic.APIConnectionError:      # network trouble, including timeouts
    ...
```

### Gotchas
- `max_tokens` too low is the most common cause of half answers. Current models think before they answer, and thinking tokens count against the same cap. The lesson's `MAX_TOKENS = 16000` leaves room.
- A large `max_tokens` on a non-streaming call can run into HTTP timeouts. For long outputs, stream (`client.messages.stream(...)`) and collect the result with `stream.get_final_message()`.

**Drill:** give `build_request` a keyword argument `max_tokens: int = MAX_TOKENS` and raise `ValueError` when it is less than 1. Add a test that `build_request("hi", max_tokens=0)` raises, and that `build_request("hi", max_tokens=500)["max_tokens"] == 500`. The existing tests must still pass unchanged.

---

## 2. A stateless API

### What "stateless" means in practice
The server keeps nothing between calls. Each request must carry everything the model should know: system prompt, every earlier user message and every earlier assistant reply. The "memory" in a chat app is a list your code owns.

```python
history = [{"role": "user", "content": "My name is Ada."}]
reply = client.messages.create(model=MODEL, max_tokens=1024, messages=history)
history.append({"role": "assistant", "content": reply.content})   # the whole content
history.append({"role": "user", "content": "What's my name?"})
reply = client.messages.create(model=MODEL, max_tokens=1024, messages=history)
```

Append `reply.content` (the list of blocks), not just the extracted text. The response can carry blocks the API expects to see again, such as `thinking` blocks and, in lesson 005, `tool_use` blocks. Dropping them is a common source of subtle bugs.

### Consequences

| Consequence | What to do |
|---|---|
| Every turn resends all earlier turns, so cost and latency grow with history | Measure and cap it (lesson 002) |
| History lives in your process | Store it (DB, cache) keyed by conversation ID if you have more than one server |
| You can edit history before sending | Useful for trimming, risky for correctness: models expect the history to be what they actually said |
| Any server can handle any turn | Easy horizontal scaling: there is no sticky session on the API side |

### Message ordering rules
- The first message must have role `user`.
- Roles normally alternate. Consecutive messages with the same role are accepted and combined into one turn, but keeping them alternating is clearer.
- On current models you can't end with an `assistant` message to "prefill" the reply. That returns a 400 (lesson 003).

### Gotcha: mutable history and recorded calls
The lesson's `FakeClient` appends the `kwargs` it receives to `self.calls` without copying. If your code builds one `messages` list and keeps appending to it, every recorded call points at the *same* list, and `calls[0]["messages"]` will show the final history, not what was sent first. Build a fresh list per request (`[*history, new_msg]`) or deep-copy in the fake (lesson 005's fake does).

**Drill:** add a `Conversation` class to `exercise/ask.py` with `__init__(self, client, system=None)` and `ask(self, question) -> str`. It keeps `self.history`, sends the full history through `build_request`-style kwargs (add a `history` parameter to `build_request`, defaulting to an empty list), and appends the assistant's `response.content` after each answer. Test with `FakeClient`: after two questions, the second recorded call has three messages with roles `user`, `assistant`, `user`, and the first recorded call still has exactly one message.

---

## 3. The response and its content blocks

### The shape
A `Message` object from the SDK looks like this (as JSON):

```json
{
  "id": "msg_...",
  "type": "message",
  "role": "assistant",
  "model": "claude-opus-5-5",
  "content": [
    {"type": "thinking", "thinking": "", "signature": "..."},
    {"type": "text", "text": "Paris is the capital of France."}
  ],
  "stop_reason": "end_turn",
  "stop_sequence": null,
  "usage": {"input_tokens": 21, "output_tokens": 154}
}
```

The SDK turns this into typed objects. Each block has a `.type`, and only text blocks have `.text`.

### Block types you will meet

| `type` | Where it comes from | What to do with it |
|---|---|---|
| `text` | The answer | Join all of them, in order |
| `thinking` | The model's reasoning step | Don't show it as the answer. Keep it in history if you continue the conversation. On `claude-opus-5-5` its text is empty by default; you still pay for the reasoning |
| `tool_use` | The model wants to call your tool (lesson 005) | Run it, reply with a `tool_result` |
| `fallback` | Server-side fallback switched models (section 5) | Informational; skip when extracting text |

New block types appear over time. Code that filters by `type == "text"` keeps working when they do. Code that assumes `content[0]` is the answer breaks.

### `usage`: log it on every call
`response.usage.input_tokens` and `response.usage.output_tokens` are what you pay for. Output tokens include thinking. With prompt caching (lesson 011) you also get `cache_creation_input_tokens` and `cache_read_input_tokens`. Logging these per request, with the model name, is the cheapest observability you will ever add.

### `request_id`: log it when things fail
Every SDK response has `response._request_id` (taken from the `request-id` HTTP header). Despite the underscore it is a public property. Put it in your error logs; it's what support will ask for.

**Drill:** add `class EmptyAnswerError(Exception)` and make `extract_text` raise it when `stop_reason == "end_turn"` but the joined text is empty or only whitespace (for example a response that contains only a `thinking` block). Add a test using the existing `response([thinking()])` helper. Then add a second test that a block of `type="fallback"` placed between two text blocks is ignored.

---

## 4. Stop reasons

### The full set
`stop_reason` is your status code. The SDK's `StopReason` type lists these values:

| `stop_reason` | Meaning | Typical handling |
|---|---|---|
| `end_turn` | The model finished | Use the answer |
| `max_tokens` | Hit your `max_tokens` cap | Truncated: raise, or retry with a higher cap |
| `stop_sequence` | Hit one of your `stop_sequences` | Expected if you set them; `response.stop_sequence` says which |
| `tool_use` | The model wants a tool run | Run the tool loop (lesson 005) |
| `pause_turn` | A server-side tool loop paused (web search, code execution) | Resend to continue; only happens with server tools |
| `refusal` | The safety system declined | Don't read `content` as an answer (section 5) |
| `model_context_window_exceeded` | Generation reached the model's context window | Treat like truncation |

### Allowlist, don't denylist
`ask.py` raises on `refusal` and `max_tokens` and accepts everything else. That is a denylist: when a new stop reason appears, your code silently treats it as success. For a plain question-answer call, an allowlist is safer:

```python
OK_STOP_REASONS = {"end_turn"}

if response.stop_reason not in OK_STOP_REASONS:
    raise UnexpectedStopError(response.stop_reason)
```

Keep the specific exceptions (`RefusalError`, `TruncatedError`) for the cases callers handle differently, and use one generic error for the rest. Lesson 003's `classify` already does this.

### Stop reasons are not HTTP errors
A refusal or a truncation is an HTTP 200. Your `try/except` around the API call never sees it. That's why "check `stop_reason` first" has to be a habit: nothing else will warn you.

### Retrying a truncation
On `max_tokens`, the usual fix is a higher cap or a request for shorter output. Retrying the same request with the same cap usually produces the same truncation and doubles the cost. If you retry, change something.

**Drill:** add `class UnexpectedStopError(Exception)` and change `extract_text` so that any `stop_reason` other than `"end_turn"` that isn't `refusal` or `max_tokens` raises it. Add a `pytest.mark.parametrize` test over `"pause_turn"`, `"tool_use"` and `"model_context_window_exceeded"`. The existing refusal and truncation tests must still raise their specific errors.

---

## 5. Refusals and server-side fallback

### What a refusal looks like
When a model's safety classifiers decline a request, you get HTTP 200 with `stop_reason == "refusal"`. `content` may be empty, or partial if the decline happened mid-answer (discard the partial). `response.stop_details` is set only for refusals and carries a `category` (for example `"cyber"` or `"bio"`; the set is open and can be `None`) and an `explanation`. Log the category; branch on `stop_reason`.

Most refusals on ordinary business traffic are false positives from a classifier, not a judgment about your user. That's why an automatic retry on another model is worth having.

### How `fallbacks="default"` works
`ask.py` sends `fallbacks="default"` with the beta `server-side-fallback-2026-07-01`. When the requested model declines, the API re-runs the same request on a fallback model it picks for that refusal category, inside the same HTTP call. You get one response back.

Ways to tell a fallback happened:

| Signal | Where |
|---|---|
| A `fallback` content block marking the switch point | `response.content` |
| An entry with `type == "fallback_message"` | `response.usage.iterations` |
| The model that produced the final message | `response.model` |

Rely on `usage.iterations` (or `response.model`) rather than the block: once a conversation has fallen back, later turns can be served directly by the fallback model for a while ("sticky" routing), and those turns carry no `fallback` block.

### Things to know
- The fallback model can refuse too. A final `stop_reason == "refusal"` means the whole chain declined.
- There is also an array form (`fallbacks=[{"model": ...}]`) under a different beta header (`server-side-fallback-2026-06-01`). Sending one header with the other form is a 400.
- Server-side fallback is a Claude API feature. It isn't accepted on the Message Batches API, and cloud platforms such as Amazon Bedrock, Vertex AI and Microsoft Foundry don't offer it; the SDK has client-side middleware for those.
- Not every model has a server-side fallback. Check the refusals page for the model you use.
- For billing details (what a declined attempt costs), read the official refusals page linked below rather than assuming.

**Drill:** add `fell_back(response) -> bool` to `exercise/ask.py`. It returns `True` when `getattr(response.usage, "iterations", None)` contains an entry whose `.type == "fallback_message"`, and `False` otherwise, including when `response` has no `usage` at all (the test fakes don't). Test it with `SimpleNamespace` objects for all three cases.

---

## 6. Testing without the network

### Why inject the client
`ask(client, ...)` takes the client as a parameter. Tests pass a fake, production passes `anthropic.Anthropic()`. No monkeypatching, no network, no key, no cost, and the tests run in milliseconds. The same pattern works for any third-party API.

### What the fake must mimic
Only what your code touches. `ask.py` touches `client.beta.messages.create(**kwargs)`, `response.stop_reason`, `response.content`, and each block's `.type` and `.text`. `SimpleNamespace` gives you attribute access with no ceremony, which is why the tests use it.

### The risk: fakes drift from reality
A fake encodes your *belief* about the API. If you believe wrong, both the code and the test are wrong together and the test still passes. Three cheap defenses:

1. **Build fakes from real SDK types** in at least one test. The SDK's response classes are Pydantic models, so you can validate a JSON fixture into the real type:

   ```python
   from anthropic.types.beta import BetaMessage

   msg = BetaMessage.model_validate({
       "id": "msg_test", "type": "message", "role": "assistant",
       "model": "claude-opus-5-5",
       "content": [
           {"type": "thinking", "thinking": "", "signature": "sig"},
           {"type": "text", "text": "Paris"},
       ],
       "stop_reason": "end_turn", "stop_sequence": None,
       "usage": {"input_tokens": 10, "output_tokens": 5},
   })
   ```

   If the shape you wrote doesn't match the SDK, `model_validate` fails loudly.
2. **Record the request and assert on it**, as `FakeClient.calls` does. Most production bugs in LLM code are in the request (wrong model, missing beta, history not sent), not in the response handling.
3. **Keep one opt-in live test** that hits the real API, skipped unless a key is present (for example `pytest.mark.skipif(not os.getenv("ANTHROPIC_API_KEY"), ...)`). Run it by hand or nightly, not on every commit, because it costs money and is non-deterministic.

### Don't assert on model wording
Live outputs vary from run to run. Assert on structure (stop reason, type of value, presence of a field), not exact text. Judging quality is what evals are for (lesson 008).

**Drill:** add a test that builds the `BetaMessage` above with `model_validate` and checks `m.extract_text(msg) == "Paris"`. Then build a second one with `"stop_reason": "refusal"` and empty `content`, and check `extract_text` raises `RefusalError`. This proves your code works on real SDK objects, not just on `SimpleNamespace`.

---

## Further reading
- [Messages API reference](https://platform.claude.com/docs/en/api/messages)
- [Handling stop reasons](https://platform.claude.com/docs/en/build-with-claude/handling-stop-reasons)
- [Refusals and fallback](https://platform.claude.com/docs/en/build-with-claude/refusals-and-fallback)
- [API errors](https://platform.claude.com/docs/en/api/errors)
- [Anthropic Python SDK](https://github.com/anthropics/anthropic-sdk-python)

Back to [the lesson](README.md).
