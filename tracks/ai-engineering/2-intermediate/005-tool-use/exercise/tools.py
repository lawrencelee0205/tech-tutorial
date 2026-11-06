"""Lesson 005: let the model call your functions, safely: clear tool contracts, errors as data, approval for side effects."""

import json
import sys

MODEL = "claude-opus-5-5"
MAX_TOKENS = 16000


class StopReasonError(Exception):
    """The response ended for a reason other than "end_turn" (refusal, max_tokens, ...)."""


def make_tool(name: str, description: str, properties: dict, required: list[str]) -> dict:
    """Build a strict tool definition.

    strict=True makes the API guarantee tool inputs match input_schema, which must
    then be a closed object: "additionalProperties": False.
    """
    # TODO: return {"name", "description", "strict": True, "input_schema": {...}}
    # where input_schema is a type "object" with properties, required and
    # additionalProperties False.
    raise NotImplementedError


# (name, description, properties, required). Descriptions say *when* to use a tool, not just what it does.
TOOL_SPECS = [
    (
        "get_order_status",
        "Look up the current status and delivery estimate of one order. "
        "Use it whenever the customer asks where an order is or when it will arrive.",
        {"order_id": {"type": "string", "description": "Order ID, e.g. 'A-1042'"}},
        ["order_id"],
    ),
    (
        "refund_order",
        "Refund an order in full. Only use it when the customer explicitly asks for a refund. "
        "A human must approve every refund; if it is declined, tell the customer a colleague will follow up.",
        {
            "order_id": {"type": "string", "description": "Order ID, e.g. 'A-1042'"},
            "reason": {"type": "string", "description": "The customer's reason, in a few words"},
        },
        ["order_id", "reason"],
    ),
]


def build_tools() -> list[dict]:
    return [make_tool(*spec) for spec in TOOL_SPECS]


# Tools with side effects that a human must approve before they run.
NEEDS_APPROVAL = {"refund_order"}


def deny_all(name: str, tool_input: dict) -> bool:
    """Safe default approver: never approve side effects."""
    return False


def run_tool_call(block, registry: dict, approve=deny_all) -> dict:
    """Execute one tool_use block and return the matching tool_result block.

    - Always set "tool_use_id" to block.id.
    - Unknown tool -> is_error result (don't crash: let the model recover).
    - Tool in NEEDS_APPROVAL and approve(name, input) is False -> is_error result saying it was declined.
    - The function raises -> is_error result with "ExceptionType: message".
    - Success: content is the return value; if it isn't a str, json.dumps(..., sort_keys=True) it.
    """
    # TODO: start from {"type": "tool_result", "tool_use_id": block.id} and add
    # "content" (and "is_error": True for each failure case above).
    # Call the function with fn(**block.input).
    raise NotImplementedError


def handle_tool_calls(response, registry: dict, approve=deny_all) -> list[dict]:
    """Run every tool_use block in the response, in order. All results go back in ONE user message."""
    # TODO: run_tool_call for each block whose .type == "tool_use".
    raise NotImplementedError


def answer_with_tools(client, question: str, registry: dict, approve=deny_all) -> str:
    """One tool round-trip: ask, run any requested tools, send results back, return the final text.

    Raise StopReasonError on refusal / max_tokens, or if the model still wants tools after
    one round (a multi-step loop is lesson 009).
    """
    # TODO:
    # 1. messages = [user question]; call client.messages.create(model, max_tokens, tools=build_tools(), messages)
    # 2. if stop_reason == "tool_use": append {"role": "assistant", "content": response.content}
    #    and {"role": "user", "content": handle_tool_calls(...)}, then call again
    # 3. raise StopReasonError unless the final stop_reason is "end_turn"
    # 4. return the joined text blocks
    raise NotImplementedError


if __name__ == "__main__":
    import anthropic
    from dotenv import load_dotenv

    load_dotenv()
    orders = {"A-1042": {"status": "shipped", "eta": "2026-11-09"}}

    def get_order_status(order_id):
        if order_id not in orders:
            raise KeyError(f"no order {order_id}")
        return orders[order_id]

    def refund_order(order_id, reason):
        return {"refunded": order_id}

    def ask_human(name, tool_input):
        return input(f"Approve {name}({tool_input})? [y/N] ").strip().lower() == "y"

    registry = {"get_order_status": get_order_status, "refund_order": refund_order}
    question = " ".join(sys.argv[1:]) or "Where is my order A-1042?"
    print(answer_with_tools(anthropic.Anthropic(), question, registry, approve=ask_human))
