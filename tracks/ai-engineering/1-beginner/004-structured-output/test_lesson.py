import json
from types import SimpleNamespace

import pytest

GOOD = {
    "title": "Checkout returning 502s",
    "severity": "high",
    "services": ["checkout", "payments-api"],
    "customer_impact": True,
    "affected_users": 1200,
}


@pytest.fixture
def m(load):
    return load("extract")


def response(text, stop_reason="end_turn"):
    return SimpleNamespace(
        content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)],
        stop_reason=stop_reason,
    )


class FakeClient:
    def __init__(self, canned):
        self.calls = []
        self.messages = SimpleNamespace(create=self._create)
        self._canned = canned

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        return self._canned


def test_build_request_uses_output_config_json_schema(m):
    req = m.build_request("db is down")
    fmt = req["output_config"]["format"]
    assert fmt == {"type": "json_schema", "schema": m.INCIDENT_SCHEMA}
    assert "output_format" not in req, "output_format is deprecated"
    assert req["model"] == "claude-opus-5-5"
    assert "db is down" in req["messages"][0]["content"]
    assert req["messages"][-1]["role"] == "user", "no assistant prefill"


def test_parse_response_ok(m):
    assert m.parse_response(response(json.dumps(GOOD))) == GOOD


def test_parse_response_stop_reasons(m):
    with pytest.raises(m.RefusalError):
        m.parse_response(response("", "refusal"))
    with pytest.raises(m.TruncatedError):
        m.parse_response(response('{"title": "Chec', "max_tokens"))


def test_parse_response_bad_json(m):
    with pytest.raises(m.InvalidOutputError):
        m.parse_response(response("Sure! Here is the JSON: {"))


def test_validate_schema_valid(m):
    assert m.validate_schema(GOOD, m.INCIDENT_SCHEMA) == []


def test_validate_schema_reports_paths(m):
    bad = {**GOOD, "severity": "urgent", "services": ["checkout", 7], "extra": 1}
    del bad["title"]
    errors = m.validate_schema(bad, m.INCIDENT_SCHEMA)
    assert any(e.startswith("$.title") for e in errors)
    assert any(e.startswith("$.severity") for e in errors)
    assert any(e.startswith("$.services[1]") for e in errors)
    assert any(e.startswith("$.extra") for e in errors)


def test_validate_schema_bool_is_not_integer(m):
    errors = m.validate_schema({**GOOD, "affected_users": True}, m.INCIDENT_SCHEMA)
    assert any(e.startswith("$.affected_users") for e in errors)


def test_validate_schema_wrong_top_level_type(m):
    assert m.validate_schema([GOOD], m.INCIDENT_SCHEMA) != []


def test_business_rules(m):
    assert m.check_business_rules(GOOD) == []
    assert m.check_business_rules({**GOOD, "title": "x" * 81})
    assert m.check_business_rules({**GOOD, "services": []})
    assert m.check_business_rules({**GOOD, "affected_users": -1, "customer_impact": False})
    assert m.check_business_rules({**GOOD, "customer_impact": False})


def test_extract_incident_end_to_end(m):
    client = FakeClient(response(json.dumps(GOOD)))
    assert m.extract_incident(client, "checkout 502s") == GOOD


def test_extract_incident_rejects_rule_violation(m):
    bad = {**GOOD, "customer_impact": False}
    with pytest.raises(m.InvalidOutputError) as info:
        m.extract_incident(FakeClient(response(json.dumps(bad))), "x")
    assert info.value.errors
