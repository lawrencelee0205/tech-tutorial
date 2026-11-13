# 005 · Tool use

> Track: `ai-engineering` · Level: intermediate · Time: ~25 min

## Why it matters (2 min)
Tool use (function calling) is how a model gets real data and takes real actions: look up an order, query a database, open a ticket. It turns a text generator into part of your system, along with all the usual risks of an API that anyone can call with arguments you didn't choose. Which tools to expose, how narrow to make them, and which actions need a human are security and product decisions, and you're the one who has to make them.

## Core concepts (8–10 min)

**The model never runs your code.** It *asks* you to:

```
you  → request with tools=[...] + user question
API  → stop_reason="tool_use", content=[text?, tool_use{id, name, input}, ...]
you  → run the function(s) yourself
you  → resend history + assistant content + user message of tool_result{tool_use_id, content}
API  → stop_reason="end_turn", final answer
```

Rules that trip people up:
- Append the **whole** assistant `content` (text and `tool_use` blocks), not just the text.
- Every `tool_use` needs a `tool_result` with the matching `tool_use_id`, and **all results go in one user message**. The model can ask for several tools at once (parallel tool use).
- If a tool fails, send the error back as a `tool_result` with `"is_error": True`. The model can often recover (fix the ID, ask the user, try another tool). Crashing the request throws that chance away.

**Tool definitions are API contracts.** The `description` is the most important field: say *when* to use the tool, what it returns, and its limits. Add `"strict": True` with a closed schema (`additionalProperties: false`) and the API guarantees the `input` matches it.

**You can't force a tool call on current models.** `tool_choice={"type": "any"}` or naming a specific tool returns a 400 on `claude-opus-5-5`. Keep the default `auto`, say in the prompt which tool to use, and handle the case where the model answers without one.

**Treat tool input as untrusted.** It's produced from user text, so a user (or a document the model read) can steer the arguments. Design for that:

| Principle | In practice |
|---|---|
| Least privilege | `get_order_status(order_id)`, not `run_sql(query)` |
| Scope to the caller | Tools check the *authenticated* user owns the order; never trust an ID the model passes |
| Human approval for side effects | Refunds, emails, deletes go through an approval step; deny by default |
| Errors as data | `is_error` results, no stack traces with secrets |

(The SDK also has a **tool runner**, `client.beta.messages.tool_runner`, that drives this loop for you. Writing it by hand once means you'll know what the runner is doing.)

## Hands-on (10–15 min)
Implement the TODOs in `exercise/tools.py`, an order-support assistant:

1. `make_tool`: a strict, closed tool definition.
2. `run_tool_call`: execute one `tool_use` block. Return `is_error` results for unknown tools, exceptions and declined approvals.
3. `handle_tool_calls`: all results, in order.
4. `answer_with_tools`: one full round-trip with the correct message shapes.

```bash
cd tracks/ai-engineering
uv run pytest 2-intermediate/005-tool-use
```

**Try it live (optional):** `uv run python 2-intermediate/005-tool-use/exercise/tools.py "I want a refund for A-1042, it arrived broken"` (you'll be asked to approve).

## Check yourself
1. The model calls `get_order_status` with an ID that doesn't exist. What should your code send back, and why not just raise?
2. Why is `run_sql(query: str)` a worse tool than `get_order_status(order_id)`, even if it's more flexible?
3. The model asks for two tools in one response. You send one `tool_result` per user message. What goes wrong?

<details>
<summary>Answers</summary>

1. A `tool_result` with `is_error: True` and a helpful message ("no order X; ask the customer to check the ID"). The model can recover. Raising ends the request and the user gets a 500.
2. It gives anyone who can influence the prompt (users, documents, injected text) your whole database. Narrow tools limit the damage, are easier to authorize, audit and evaluate, and the model uses them more reliably.
3. The API requires every `tool_use` in an assistant turn to be answered in the very next user message, so splitting is rejected or confuses the turn structure. Send all `tool_result` blocks together in one user message.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (the tool-use round trip, tool contracts, tool choice, parallel calls and errors as data, untrusted tool input), each with a drill
- [Tool use overview](https://platform.claude.com/docs/en/agents-and-tools/tool-use/overview)
- [Writing effective tools for agents](https://www.anthropic.com/engineering/writing-tools-for-agents)

## Next
→ [006 · Embeddings](../006-embeddings/)
