from types import SimpleNamespace

import pytest


@pytest.fixture
def m(load):
    return load("ask")


def text(t):
    return SimpleNamespace(type="text", text=t)


def thinking():
    return SimpleNamespace(type="thinking", thinking="")


def response(blocks, stop_reason="end_turn"):
    return SimpleNamespace(content=blocks, stop_reason=stop_reason)


class FakeClient:
    """Records the request and returns a canned response, like client.beta.messages.create."""

    def __init__(self, canned):
        self.calls = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))
        self._canned = canned

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        return self._canned


def test_build_request_basics(m):
    req = m.build_request("What is DNS?")
    assert req["model"] == "claude-opus-5-5"
    assert req["max_tokens"] >= 1024
    assert req["messages"] == [{"role": "user", "content": "What is DNS?"}]
    assert "system" not in req


def test_build_request_with_system(m):
    assert m.build_request("hi", system="Be terse.")["system"] == "Be terse."


def test_build_request_enables_fallback(m):
    req = m.build_request("hi")
    assert req["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in req["betas"]


def test_extract_text_skips_thinking_and_joins_blocks(m):
    resp = response([thinking(), text("Paris "), text("is the capital.")])
    assert m.extract_text(resp) == "Paris is the capital."


def test_extract_text_raises_on_refusal(m):
    with pytest.raises(m.RefusalError):
        m.extract_text(response([], stop_reason="refusal"))


def test_extract_text_raises_on_truncation(m):
    with pytest.raises(m.TruncatedError):
        m.extract_text(response([text("half a sen")], stop_reason="max_tokens"))


def test_ask_sends_request_and_returns_text(m):
    client = FakeClient(response([text("42")]))
    assert m.ask(client, "Meaning of life?", system="Be terse.") == "42"
    assert client.calls[0]["messages"][0]["content"] == "Meaning of life?"
    assert client.calls[0]["system"] == "Be terse."
