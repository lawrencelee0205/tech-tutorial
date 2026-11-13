# 005 · Deep dive: Tool use

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/tools.py` plus a test you add to `test_lesson.py`. Check it with `uv run pytest 2-intermediate/005-tool-use` (run from `tracks/ai-engineering`). No API key needed: drills use the test file's `FakeClient`, `tool_use` and `response` helpers.

Contents:
1. [The tool-use round trip](#1-the-tool-use-round-trip)
2. [Tool definitions are contracts](#2-tool-definitions-are-contracts)
3. [Tool choice on current models](#3-tool-choice-on-current-models)
4. [Parallel calls and errors as data](#4-parallel-calls-and-errors-as-data)
5. [Treat tool input as untrusted](#5-treat-tool-input-as-untrusted)

---

## 1. The tool-use round trip

### The exact message shapes
After one round, the `messages` you send on the second call look like this:

```python
[
    {"role": "user", "content": "Where is A-1042?"},
    {"role": "assistant", "content": [                      # response.content, unchanged
        # thinking block(s), maybe a text block, then:
        {"type": "tool_use", "id": "toolu_01...", "name": "get_order_status",
         "input": {"order_id": "A-1042"}},
    ]},
    {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "toolu_01...",
         "content": '{"eta": "2026-11-09", "status": "shipped"}'},
    ]},
]
```

Rules the API enforces:

| Rule | If you break it |
|---|---|
| The assistant turn is sent back as the model produced it | Lost `tool_use` blocks mean orphaned `tool_result`s, which the API rejects; lost `thinking` blocks lose the model's reasoning |
| Every `tool_use` gets a `tool_result` with the same id | 400 error |
| The results come in the very next user message | 400 error |
| `tool_result` blocks come first in that user message; extra text goes after them | Text before the results can be rejected |

`answer_with_tools` passes `response.content` (SDK objects) straight back in `messages`. The SDK serializes them, so you don't need to convert them to dicts yourself.

### What `tool_result.content` can hold
A string (what this lesson uses) or a list of content blocks, for example several `text` blocks or an `image`. Return what the model needs to answer, not your whole internal object: every byte is input tokens on this call and every later call in the conversation.

### Thinking between tool calls
On `claude-opus-5-5` the model thinks before deciding on tools, and the assistant turn can contain `thinking` blocks before each `tool_use`. Sending the assistant content back unchanged keeps them in place. Don't filter or reorder that list.

### The SDK's tool runner
Once you've written the loop by hand, you can let the SDK drive it. The tool runner (beta) builds the schema from a Python function's signature and docstring, runs the tool when asked, and loops until the model stops calling tools:

```python
from anthropic import beta_tool

@beta_tool
def get_order_status(order_id: str) -> str:
    """Look up the current status and delivery estimate of one order.

    Args:
        order_id: Order ID, e.g. 'A-1042'.
    """
    ...

runner = client.beta.messages.tool_runner(
    model="claude-opus-5-5",
    max_tokens=16000,
    tools=[get_order_status],
    messages=[{"role": "user", "content": "Where is A-1042?"}],
)
final = runner.until_done()
```

The runner calls your tools automatically. For side effects, put the approval check inside the tool function itself (return a "declined" result instead of acting), the same idea as `NEEDS_APPROVAL` here. Multi-step loops are lesson 009.

**Drill:** add a test where the first response's content is `[text("Let me check."), tool_use("t1", "get_order_status", {"order_id": "A-1"})]`. Assert that the second recorded call's assistant message contains both blocks, in that order, and that the user message after it contains exactly one `tool_result`, for `t1`. If your implementation passes on the first try, break it on purpose (send back only the `tool_use` blocks) and watch the test catch it.

---

## 2. Tool definitions are contracts

### What the model actually sees
The model decides *whether* to call a tool, *which* one and *with what arguments* based on the `name`, `description` and `input_schema` you send. It doesn't see your function's code. Treat these the way you'd treat a public API's documentation, because that's what they are.

| Field | Write it like this |
|---|---|
| `name` | A verb and a noun in snake_case: `get_order_status`, `refund_order`. No vague names like `helper` or `do_action` |
| `description` | When to use it, what it returns, what it can't do, and side effects. Several sentences is normal |
| Property `description` | Format and an example: `"Order ID, e.g. 'A-1042'"` |
| `enum` | Whenever the set of valid values is fixed |
| `required` | Only what the tool truly needs |

The lesson's `TOOL_SPECS` descriptions say *when* to call each tool ("Use it whenever the customer asks where an order is"). Trigger conditions like this make the model call tools more reliably than a bare "Gets order status".

### `strict: True`
With `"strict": True` and a closed schema (`"additionalProperties": False`, every field accounted for), the API guarantees that `block.input` validates against `input_schema`. Without it, the model usually produces valid input, but "usually" means you need defensive code. Strict mode removes a class of bugs (missing required field, wrong type, invented field), not the need to check *values* ("is this order ID real, and does this user own it?").

### Overlapping tools confuse the model
Two tools that could both answer a question (`get_order` and `get_order_status`) make the choice ambiguous. Prefer fewer tools with clear boundaries. If you must have similar tools, say in each description when to use it *instead of* the other.

### Tool definitions cost tokens
The tool list is part of the input on every request. A few tools are cheap. Dozens of verbose tools add thousands of input tokens to every call, and to every step of an agent loop. Count them with `count_tokens` (lesson 002), and keep the definitions stable so prompt caching can cover them.

**Drill:** add a "lint" test, `test_tool_specs_are_well_formed`, that loops over `m.build_tools()` and checks: every description is at least 60 characters, every property has a non-empty `description`, `required` is a subset of `properties`, and names match `^[a-z][a-z0-9_]*$`. Then add a third spec to `TOOL_SPECS`, `list_recent_orders` with a `status` property that uses an `enum` of `"processing"`, `"shipped"` and `"delivered"`, and make sure the lint passes. (You'll need to update `test_build_tools`, which pins the list of names.)

---

## 3. Tool choice on current models

### The options

| `tool_choice` | Meaning | On `claude-opus-5-5` |
|---|---|---|
| `{"type": "auto"}` (default) | The model decides | Supported |
| `{"type": "none"}` | The model may not call tools | Supported |
| `{"type": "any"}` | Must call some tool | 400 error |
| `{"type": "tool", "name": ...}` | Must call that tool | 400 error |

Any `tool_choice` can also carry `"disable_parallel_tool_use": True`, which with `auto` means *at most one* tool call per response.

### Working without forced calls
1. **Say it in the prompt.** "Use `get_order_status` to answer questions about an order's location" in the system prompt, plus a good tool description, gets reliable calls.
2. **Handle the no-call case.** With `auto`, the model can answer directly. Sometimes that's right ("hello" needs no tool). When it isn't, detect it: a response with `stop_reason == "end_turn"` and no `tool_use` block, for a question you know needs data. Then re-prompt once, or tell the user you couldn't look it up. Don't present a guessed answer as fact.
3. **If you only wanted JSON**, you don't need a tool. Old code sometimes forced a dummy tool call to get structured data. Use structured outputs (lesson 004) instead.

### `none` is useful
`tool_choice={"type": "none"}` lets you keep the tool definitions in the request (so the prompt prefix, and its cache, stays identical) while making sure the model writes a final answer. Handy for a "summarize what you found" step at the end of a loop.

**Drill:** add a keyword argument `parallel: bool = True` to `answer_with_tools`. When it's `False`, send `tool_choice={"type": "auto", "disable_parallel_tool_use": True}` on both calls; when it's `True`, don't send `tool_choice` at all. Test both with `FakeClient` by inspecting `client.calls[0]`. Add a third assertion that no call ever sends a `tool_choice` whose type is `"any"` or `"tool"`.

---

## 4. Parallel calls and errors as data

### Parallel tool use
The model can ask for several tools in one response, for example the status of two orders. `handle_tool_calls` runs them in order and returns all the results; `answer_with_tools` sends them back in **one** user message. Splitting results across several messages breaks the turn structure, and returning them separately also teaches the model, through the history, not to make parallel calls.

Running the calls *concurrently* is an optimization you can add later (a thread pool, or `asyncio.gather` for async tools). If you do: keep results in the same order as the `tool_use` blocks, and keep human approvals sequential. Nobody wants three approval prompts at once.

### Why errors go back as data
When a tool fails, you have two choices: raise (the request dies, the user gets a 500) or tell the model. With `is_error: True`, the model sees the failure and can often recover:

| Failure | What the model can do with an error result |
|---|---|
| Unknown order ID | Ask the customer to check the ID |
| Approval declined | Tell the customer a colleague will follow up |
| Timeout in a downstream service | Try once more, or say the system is busy |
| Unknown tool name | Pick a real tool |

### Writing good error messages for a model
- **Say what went wrong and what to do next**: "No order A-1043. Order IDs look like 'A-1042'; ask the customer to check it."
- **Don't leak internals.** `str(exc)` can contain SQL, file paths, hostnames or tokens. `run_tool_call` uses `"ExceptionType: message"`, which is fine for a toy. In production, map known exceptions to safe messages and log the full stack trace on your side only.
- **Keep it short.** An error message is input tokens too.

### Large results
A tool that returns a 2 MB JSON document doesn't fail, it just costs a fortune and can push the conversation toward the context limit. Cap result size, paginate ("first 20 of 340 orders; call again with `page=2`") or summarize before returning.

**Drill:** add a `max_chars: int = 2000` keyword argument to `run_tool_call` (and pass it through `handle_tool_calls`). When a successful result's content is longer, cut it to `max_chars` and append `"\n[truncated: N more characters]"`. Test with a fake tool in a local registry that returns `"x" * 5000`: the content starts with 2000 `x` characters, ends with the truncation note, and `is_error` is not set.

---

## 5. Treat tool input as untrusted

### Why
The arguments in `block.input` are generated from text. That text includes the user's messages and anything the model has read: retrieved documents, emails, web pages, earlier tool results. Anyone who can put text in front of the model can try to steer the arguments. Treat `block.input` exactly like the body of a public HTTP request.

### Design rules

| Rule | In practice |
|---|---|
| Least privilege | `get_order_status(order_id)`, never `run_sql(query)` or `http_get(url)` |
| Authorization comes from your session, not the model | The tool knows the authenticated user from your server-side context and checks ownership. Never accept a `user_id` argument from the model |
| Same error for "not found" and "not yours" | Otherwise the tool tells an attacker which IDs exist |
| Human approval for side effects, deny by default | `NEEDS_APPROVAL` plus `deny_all` |
| Validate values | Strict mode checks types; your code checks formats, ranges and existence |
| Rate-limit and audit | Log every call with user, tool, input and result status |

### Approval done properly
`approve(name, input)` in this lesson is a function call. In a real system:

- The approver should see exactly what will run (tool, arguments, affected record), not the model's summary of it.
- Approval should be bound to those exact arguments, so that what runs is what was approved.
- Store approvals with who approved what and when.
- Decide what happens on timeout. "Deny" is the safe default.

### Scoping with closures
A clean way to enforce "the tool only sees the current user's data" is to build the registry per request, closing over the authenticated user:

```python
def make_registry(user_id: str, orders: dict) -> dict:
    def get_order_status(order_id: str):
        order = orders.get(order_id)
        if order is None or order["owner"] != user_id:
            raise LookupError(f"no order {order_id} on this account")
        return {"status": order["status"], "eta": order["eta"]}
    return {"get_order_status": get_order_status}
```

The model can pass any `order_id` it likes; it can never widen what the tool is allowed to read.

**Drill:** add `make_registry(user_id, orders)` like the one above to `exercise/tools.py`, with both `get_order_status` and `refund_order` scoped to the user. Test with two users' orders: Alice asking for Bob's order gets an `is_error` result, and its `content` is identical (apart from the order ID) to the result for an ID that doesn't exist at all. Also check the returned status dict contains no `owner` field.

---

## Further reading
- [Tool use overview](https://platform.claude.com/docs/en/agents-and-tools/tool-use/overview)
- [Structured outputs (strict tool use)](https://platform.claude.com/docs/en/build-with-claude/structured-outputs)
- [Writing effective tools for agents](https://www.anthropic.com/engineering/writing-tools-for-agents)
- [Anthropic Python SDK](https://github.com/anthropics/anthropic-sdk-python)
- [OWASP Top 10 for LLM Applications](https://owasp.org/www-project-top-10-for-large-language-model-applications/)

Back to [the lesson](README.md).
