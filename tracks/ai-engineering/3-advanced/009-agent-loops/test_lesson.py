import copy
import json
from types import SimpleNamespace

import pytest

TOOLS = [{"name": "get_service", "description": "x", "input_schema": {"type": "object"}}]


@pytest.fixture
def m(load):
    return load("agent")


def text(t):
    return SimpleNamespace(type="text", text=t)


def tool_use(id, name, input):
    return SimpleNamespace(type="tool_use", id=id, name=name, input=input)


def response(blocks, stop_reason="end_turn", tokens=(100, 20)):
    return SimpleNamespace(
        content=blocks, stop_reason=stop_reason,
        usage=SimpleNamespace(input_tokens=tokens[0], output_tokens=tokens[1]),
    )


class ScriptedClient:
    """Plays back responses in order (repeating the last one) and snapshots each request."""

    def __init__(self, *responses):
        self.calls = []
        self.messages = SimpleNamespace(create=self._create)
        self._responses = list(responses)

    def _create(self, **kwargs):
        self.calls.append(copy.deepcopy(kwargs))
        return self._responses.pop(0) if len(self._responses) > 1 else self._responses[0]


SERVICES = {"checkout": {"error_rate": 0.04}, "search": {"error_rate": 0.001}}
REGISTRY = {"get_service": lambda name: SERVICES[name]}


def test_truncate(m):
    assert m.truncate("short", 10) == "short"
    assert m.truncate("x" * 15, 10) == "x" * 10 + "\n...[truncated 5 chars]"


def test_execute_tool_success_and_errors(m):
    ok = m.execute_tool(tool_use("t1", "get_service", {"name": "search"}), REGISTRY)
    assert ok["tool_use_id"] == "t1" and json.loads(ok["content"]) == SERVICES["search"]
    assert not ok.get("is_error")
    missing = m.execute_tool(tool_use("t2", "get_service", {"name": "nope"}), REGISTRY)
    assert missing["is_error"] is True and "KeyError" in missing["content"]
    unknown = m.execute_tool(tool_use("t3", "rm_rf", {}), REGISTRY)
    assert unknown["is_error"] is True


def test_execute_tool_truncates_big_output(m):
    big = m.execute_tool(tool_use("t", "dump", {}), {"dump": lambda: "y" * 5000})
    assert len(big["content"]) < 2100 and big["content"].endswith("chars]")


def test_agent_multi_step_run(m):
    client = ScriptedClient(
        response([text("Checking."), tool_use("a", "get_service", {"name": "checkout"}),
                  tool_use("b", "get_service", {"name": "search"})], "tool_use"),
        response([tool_use("c", "get_service", {"name": "nope"})], "tool_use"),
        response([text("checkout is above 1%.")]),
    )
    out = m.run_agent(client, "Which services are unhealthy?", TOOLS, REGISTRY, system="Be brief.")
    assert out.status == "done"
    assert out.text == "checkout is above 1%."
    assert out.iterations == 3
    assert out.tool_calls == ["get_service", "get_service", "get_service"]
    assert (out.input_tokens, out.output_tokens) == (300, 60)
    assert client.calls[0]["system"] == "Be brief." and client.calls[0]["tools"] == TOOLS

    second = client.calls[1]["messages"]
    assert [msg["role"] for msg in second] == ["user", "assistant", "user"]
    assert [r["tool_use_id"] for r in second[2]["content"]] == ["a", "b"], "all results in ONE user message"

    third = client.calls[2]["messages"]
    assert third[-1]["content"][0]["is_error"] is True, "tool errors go back to the model"


class NeverDoneClient:
    """Always asks for another tool call, with a different input each time."""

    def __init__(self):
        self.calls = 0
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        self.calls += 1
        return response([tool_use(f"x{self.calls}", "get_service", {"name": "search", "page": self.calls})], "tool_use")


def test_agent_stops_at_max_iterations(m):
    client = NeverDoneClient()
    registry = {"get_service": lambda name, page: SERVICES[name]}
    out = m.run_agent(client, "loop forever", TOOLS, registry, max_iterations=4)
    assert out.status == "max_iterations"
    assert out.iterations == 4 and client.calls == 4


def test_agent_detects_stuck_loop(m):
    same = response([tool_use("x", "get_service", {"name": "search"})], "tool_use")
    out = m.run_agent(ScriptedClient(same), "t", TOOLS, REGISTRY, max_iterations=10, max_repeats=2)
    assert out.status == "stuck"
    assert out.iterations == 3
    assert out.tool_calls == ["get_service", "get_service"]


@pytest.mark.parametrize("reason", ["refusal", "max_tokens"])
def test_agent_reports_bad_stop_reasons(m, reason):
    out = m.run_agent(ScriptedClient(response([], reason)), "t", TOOLS, REGISTRY)
    assert out.status == reason and out.iterations == 1
