import copy
from types import SimpleNamespace

import pytest

SECURITY = ("To reset your password open Settings then Security and click Reset password. "
            "Reset links expire after 30 minutes.")
BILLING = "Invoices are emailed on the first day of each month. Refunds take 5 to 10 business days."


@pytest.fixture
def m(load):
    return load("rag")


def make_index(m):
    idx = m.Index(chunk_size=8, overlap=2)
    idx.add("security", SECURITY)
    idx.add("billing", BILLING)
    return idx


def response(text, stop_reason="end_turn"):
    return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], stop_reason=stop_reason)


class FakeClient:
    def __init__(self, canned):
        self.calls = []
        self.messages = SimpleNamespace(create=self._create)
        self._canned = canned

    def _create(self, **kwargs):
        self.calls.append(copy.deepcopy(kwargs))
        return self._canned


def test_add_chunks_with_ids(m):
    idx = m.Index(chunk_size=8, overlap=2)
    n = idx.add("security", SECURITY)
    assert n == len(idx.chunks) >= 2
    assert [c.id for c in idx.chunks][:2] == ["security#0", "security#1"]
    assert all(c.doc_id == "security" and len(c.vector) == 256 for c in idx.chunks)


def test_re_adding_replaces_stale_chunks(m):
    idx = m.Index(chunk_size=8, overlap=2)
    idx.add("security", SECURITY)
    idx.add("security", "Password reset links now expire after 10 minutes.")
    assert all("30" not in c.text for c in idx.chunks)
    assert [c.id for c in idx.chunks] == ["security#0"]


def test_search_ranks_relevant_chunk_first(m):
    index = make_index(m)
    results = index.search("when do reset links expire", k=2)
    assert results[0][0].doc_id == "security"
    assert "expire" in results[0][0].text
    assert results[0][1] >= results[-1][1]


def test_search_applies_min_score(m):
    index = make_index(m)
    assert index.search("kubernetes autoscaling", k=3) == []


def test_build_context_respects_budget(m):
    index = make_index(m)
    results = index.search("reset password refunds invoices", k=4, min_score=0.0)
    full = m.build_context(results, max_chars=10_000)
    assert full.count("<source id=") == 4
    assert full.startswith(f'<source id="{results[0][0].id}">\n{results[0][0].text}\n</source>')
    first_two = len(m.build_context(results[:2], 10_000))
    assert m.build_context(results, max_chars=first_two).count("<source id=") == 2
    assert m.build_context(results, max_chars=10) == ""


def test_rag_request_shape(m):
    req = m.build_rag_request("How long?", '<source id="a#0">\nx\n</source>')
    content = req["messages"][0]["content"]
    assert content.index("<sources>") < content.index("<question>"), "documents before the question"
    assert m.NO_ANSWER in req["system"]
    assert req["model"] == "claude-opus-5-5"


def test_extract_citations(m):
    answer = "Links expire in 30 min [security#1]. Reset in Settings [security#0][security#1]."
    assert m.extract_citations(answer) == ["security#1", "security#0"]


def test_unknown_citations(m):
    index = make_index(m)
    results = index.search("reset links expire", k=1)
    good = results[0][0].id
    assert m.unknown_citations(f"Yes [{good}] and [made-up#9]", results) == ["made-up#9"]


def test_answer_question_grounded(m):
    index = make_index(m)
    retrieved = index.search("When do reset links expire?", k=2)
    client = FakeClient(response(f"After 30 minutes [{retrieved[0][0].id}]."))
    out = m.answer_question(client, index, "When do reset links expire?", k=2)
    assert out["sources"] == [c.id for c, _ in retrieved]
    assert out["unknown_citations"] == []
    assert "<source id=" in client.calls[0]["messages"][0]["content"]


def test_answer_question_flags_made_up_citation(m):
    index = make_index(m)
    client = FakeClient(response("After 30 minutes [policy#7]."))
    assert m.answer_question(client, index, "When do reset links expire?")["unknown_citations"] == ["policy#7"]


def test_answer_question_skips_model_when_nothing_retrieved(m):
    index = make_index(m)
    client = FakeClient(response("should not be called"))
    out = m.answer_question(client, index, "kubernetes autoscaling")
    assert out == {"answer": m.NO_ANSWER, "sources": [], "unknown_citations": []}
    assert client.calls == []


def test_answer_question_checks_stop_reason(m):
    index = make_index(m)
    with pytest.raises(m.StopReasonError):
        m.answer_question(FakeClient(response("", "refusal")), index, "reset password")
