import copy
import json
from types import SimpleNamespace

import pytest


@pytest.fixture
def m(load):
    return load("tools")


def text(t):
    return SimpleNamespace(type="text", text=t)


def tool_use(id, name, input):
    return SimpleNamespace(type="tool_use", id=id, name=name, input=input)


def response(blocks, stop_reason="end_turn"):
    return SimpleNamespace(content=blocks, stop_reason=stop_reason)


class FakeClient:
    """Returns canned responses in order and snapshots each request."""

    def __init__(self, *responses):
        self.calls = []
        self.messages = SimpleNamespace(create=self._create)
        self._responses = list(responses)

    def _create(self, **kwargs):
        self.calls.append(copy.deepcopy(kwargs))
        return self._responses.pop(0)


ORDERS = {"A-1": {"status": "shipped", "eta": "2026-11-09"}}


def get_order_status(order_id):
    return ORDERS[order_id]


REFUNDS = []


def refund_order(order_id, reason):
    REFUNDS.append(order_id)
    return "refunded"


REGISTRY = {"get_order_status": get_order_status, "refund_order": refund_order}


def test_make_tool_is_strict_and_closed(m):
    tool = m.make_tool("f", "does f", {"x": {"type": "string"}}, ["x"])
    assert tool["name"] == "f" and tool["description"] == "does f"
    assert tool["strict"] is True
    assert tool["input_schema"] == {
        "type": "object",
        "properties": {"x": {"type": "string"}},
        "required": ["x"],
        "additionalProperties": False,
    }


def test_build_tools(m):
    names = [t["name"] for t in m.build_tools()]
    assert names == ["get_order_status", "refund_order"]


def test_run_tool_call_success_serialises_json(m):
    result = m.run_tool_call(tool_use("t1", "get_order_status", {"order_id": "A-1"}), REGISTRY)
    assert result["type"] == "tool_result" and result["tool_use_id"] == "t1"
    assert json.loads(result["content"]) == ORDERS["A-1"]
    assert not result.get("is_error")


def test_run_tool_call_unknown_tool_is_error(m):
    result = m.run_tool_call(tool_use("t2", "drop_database", {}), REGISTRY)
    assert result["is_error"] is True and result["tool_use_id"] == "t2"


def test_run_tool_call_exception_is_error(m):
    result = m.run_tool_call(tool_use("t3", "get_order_status", {"order_id": "nope"}), REGISTRY)
    assert result["is_error"] is True
    assert "KeyError" in result["content"]


def test_side_effect_needs_approval(m):
    REFUNDS.clear()
    block = tool_use("t4", "refund_order", {"order_id": "A-1", "reason": "late"})
    denied = m.run_tool_call(block, REGISTRY)  # default approver denies
    assert denied["is_error"] is True and REFUNDS == []
    approved = m.run_tool_call(block, REGISTRY, approve=lambda name, inp: True)
    assert approved["content"] == "refunded" and REFUNDS == ["A-1"]


def test_handle_tool_calls_runs_all_in_order(m):
    resp = response(
        [text("Checking both."), tool_use("a", "get_order_status", {"order_id": "A-1"}),
         tool_use("b", "nope", {})],
        stop_reason="tool_use",
    )
    results = m.handle_tool_calls(resp, REGISTRY)
    assert [r["tool_use_id"] for r in results] == ["a", "b"]


def test_answer_with_tools_round_trip(m):
    first = response([tool_use("t1", "get_order_status", {"order_id": "A-1"})], stop_reason="tool_use")
    final = response([text("Your order ships on the 9th.")])
    client = FakeClient(first, final)
    assert m.answer_with_tools(client, "Where is A-1?", REGISTRY) == "Your order ships on the 9th."
    assert client.calls[0]["tools"] == m.build_tools()
    second_messages = client.calls[1]["messages"]
    assert [msg["role"] for msg in second_messages] == ["user", "assistant", "user"]
    assert second_messages[1]["content"][0].type == "tool_use", "send back the assistant's full content"
    assert second_messages[2]["content"][0]["tool_use_id"] == "t1"


def test_answer_without_tool_call(m):
    client = FakeClient(response([text("Hi!")]))
    assert m.answer_with_tools(client, "hello", REGISTRY) == "Hi!"
    assert len(client.calls) == 1


def test_answer_raises_if_model_keeps_calling_tools(m):
    again = response([tool_use("x", "get_order_status", {"order_id": "A-1"})], stop_reason="tool_use")
    with pytest.raises(m.StopReasonError):
        m.answer_with_tools(FakeClient(again, again), "?", REGISTRY)
