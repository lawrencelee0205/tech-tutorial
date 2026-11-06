"""Lesson 009: a hand-written agent loop with the guards production needs: iteration cap,
stuck detection, tool errors as data, bounded tool output and token accounting."""

import json
import sys
from collections import Counter
from dataclasses import dataclass, field

MODEL = "claude-opus-5-5"
MAX_TOKENS = 16000
MAX_TOOL_RESULT_CHARS = 2000


@dataclass
class AgentResult:
    status: str  # "done" | "max_iterations" | "stuck" | "refusal" | "max_tokens"
    text: str  # text of the last response ("" if there was none)
    iterations: int  # number of model calls made
    tool_calls: list[str] = field(default_factory=list)  # tool names, in call order
    input_tokens: int = 0
    output_tokens: int = 0


def truncate(text: str, limit: int = MAX_TOOL_RESULT_CHARS) -> str:
    """Cap tool output so one huge result can't flood the context window.

    If text is longer than limit, keep the first `limit` chars and append
    f"\\n...[truncated {n} chars]" where n is the number of chars dropped.
    """
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n...[truncated {len(text) - limit} chars]"


def execute_tool(block, registry: dict) -> dict:
    """Run one tool_use block; always return a tool_result (errors become is_error results).

    Non-str return values are json.dumps(..., sort_keys=True)'d; content is always truncate()'d.
    """
    result = {"type": "tool_result", "tool_use_id": block.id}
    fn = registry.get(block.name)
    if fn is None:
        return {**result, "content": f"Error: unknown tool {block.name!r}", "is_error": True}
    try:
        output = fn(**block.input)
    except Exception as exc:
        return {**result, "content": truncate(f"Error: {type(exc).__name__}: {exc}"), "is_error": True}
    content = output if isinstance(output, str) else json.dumps(output, sort_keys=True)
    return {**result, "content": truncate(content)}


def call_key(block) -> str:
    """Identity of a tool call for loop detection: name plus canonical JSON of the input."""
    return f"{block.name}:{json.dumps(block.input, sort_keys=True)}"


def run_agent(client, task: str, tools: list[dict], registry: dict, system: str | None = None,
              max_iterations: int = 10, max_repeats: int = 3) -> AgentResult:
    """Call the model, run requested tools, repeat until it stops asking for tools.

    - Add up usage.input_tokens / usage.output_tokens from every response.
    - stop_reason "end_turn" -> status "done". Any other non-"tool_use" stop reason
      (e.g. "refusal", "max_tokens") -> return with that stop reason as the status.
    - "tool_use": append the assistant's full content, run every tool_use block, append
      ONE user message with all tool_result blocks, and loop.
    - If any identical call (same call_key) is requested more than max_repeats times in
      total, stop with status "stuck" (before running it again).
    - After max_iterations model calls without finishing, return status "max_iterations".
    """
    messages = [{"role": "user", "content": task}]
    result = AgentResult(status="max_iterations", text="", iterations=0)
    seen = Counter()
    for _ in range(max_iterations):
        request = {"model": MODEL, "max_tokens": MAX_TOKENS, "tools": tools, "messages": messages}
        if system is not None:
            request["system"] = system
        response = client.messages.create(**request)
        result.iterations += 1
        result.input_tokens += response.usage.input_tokens
        result.output_tokens += response.usage.output_tokens
        result.text = "".join(block.text for block in response.content if block.type == "text")

        if response.stop_reason != "tool_use":
            result.status = "done" if response.stop_reason == "end_turn" else response.stop_reason
            return result

        messages.append({"role": "assistant", "content": response.content})
        tool_results = []
        for block in response.content:
            if block.type != "tool_use":
                continue
            seen[call_key(block)] += 1
            if seen[call_key(block)] > max_repeats:
                result.status = "stuck"
                return result
            result.tool_calls.append(block.name)
            tool_results.append(execute_tool(block, registry))
        messages.append({"role": "user", "content": tool_results})
    return result


if __name__ == "__main__":
    import anthropic
    from dotenv import load_dotenv

    load_dotenv()
    services = {"checkout": {"owner": "team-payments", "error_rate": 0.042}, "search": {"owner": "team-discovery", "error_rate": 0.001}}

    def list_services():
        return sorted(services)

    def get_service(name):
        return services[name]

    def tool(name, description, properties):
        return {"name": name, "description": description, "strict": True,
                "input_schema": {"type": "object", "properties": properties,
                                 "required": list(properties), "additionalProperties": False}}

    tools = [
        tool("list_services", "List the names of all services.", {}),
        tool("get_service", "Get the owner and current error rate (0-1) of one service.", {"name": {"type": "string"}}),
    ]
    task = " ".join(sys.argv[1:]) or "Which services have an error rate above 1%, and which team owns them?"
    out = run_agent(anthropic.Anthropic(), task, tools, {"list_services": list_services, "get_service": get_service})
    print(out.status, out.tool_calls, f"{out.input_tokens} in / {out.output_tokens} out")
    print(out.text)
