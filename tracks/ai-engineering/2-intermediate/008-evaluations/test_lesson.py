import pytest


@pytest.fixture
def m(load):
    return load("evals")


def results(m, passed_by_id):
    return [m.Result(cid, passed, "out") for cid, passed in passed_by_id.items()]


def test_grade_exact_normalises(m):
    assert m.grade_exact("  Paris\n", "paris")
    assert m.grade_exact("New   York", "new york")
    assert not m.grade_exact("Paris, France", "Paris")


def test_grade_contains(m):
    assert m.grade_contains("HTTP 404 means Not  Found.", ["not found", "404"])
    assert not m.grade_contains("Server error", ["not found"])


def test_judge_prompt_contains_parts(m):
    p = m.build_judge_prompt("Q?", "A.", "Must mention retries.")
    for part in ["Q?", "A.", "Must mention retries.", "VERDICT"]:
        assert part in p


def test_parse_verdict(m):
    assert m.parse_verdict("Looks right.\nVERDICT: PASS") is True
    assert m.parse_verdict("verdict: fail") is False
    # The judge restated the format, then decided: the last verdict wins.
    assert m.parse_verdict("I must answer VERDICT: PASS or VERDICT: FAIL.\nVERDICT: FAIL") is False


def test_parse_verdict_missing_is_error(m):
    with pytest.raises(ValueError):
        m.parse_verdict("The answer is pretty good.")


def test_grade_with_fake_judge(m):
    seen = []

    def judge(prompt):
        seen.append(prompt)
        return "Mentions retries.\nVERDICT: PASS"

    assert m.grade_with_judge(judge, "Explain idempotency", "Safe to retry.", "mentions retries") is True
    assert "Safe to retry." in seen[0]


def test_run_eval_mixed_graders(m):
    cases = [
        m.Case("a", "capital of France", "Paris"),
        m.Case("b", "what is 404", ["not found"], "contains"),
        m.Case("c", "explain idempotency", "mentions retries", "judge"),
    ]
    answers = {"capital of France": "paris", "what is 404": "Not Found", "explain idempotency": "no idea"}
    out = m.run_eval(cases, lambda q: answers[q], judge=lambda p: "VERDICT: FAIL")
    assert [(r.case_id, r.passed) for r in out] == [("a", True), ("b", True), ("c", False)]
    assert out[0].output == "paris"


def test_run_eval_records_system_errors(m):
    def flaky(q):
        raise TimeoutError("upstream timed out")

    out = m.run_eval([m.Case("a", "q", "x"), m.Case("b", "q", "x")], flaky)
    assert [r.passed for r in out] == [False, False]
    assert out[0].error == "TimeoutError: upstream timed out" and out[0].output is None


def test_run_eval_records_judge_errors(m):
    out = m.run_eval([m.Case("c", "q", "rubric", "judge")], lambda q: "answer", judge=lambda p: "hmm")
    assert out[0].passed is False and out[0].error.startswith("grader: ")


def test_run_eval_unknown_grader_raises(m):
    with pytest.raises(ValueError):
        m.run_eval([m.Case("a", "q", "x", "regex")], lambda q: "x")


def test_pass_rate(m):
    assert m.pass_rate(results(m, {"a": True, "b": False, "c": True, "d": True})) == 0.75
    assert m.pass_rate([]) == 0.0


def test_compare_finds_regressions_and_fixes(m):
    base = results(m, {"a": True, "b": False, "c": True, "d": False})
    cand = results(m, {"a": False, "b": True, "c": True, "d": True})
    diff = m.compare(base, cand)
    assert diff["regressions"] == ["a"]
    assert diff["fixes"] == ["b", "d"]
    assert diff["delta"] == pytest.approx(0.25)


def test_compare_rejects_different_datasets(m):
    with pytest.raises(ValueError):
        m.compare(results(m, {"a": True}), results(m, {"b": True}))


def test_should_ship(m):
    base = results(m, {"a": True, "b": False, "c": True, "d": False})
    better_but_breaks_a = results(m, {"a": False, "b": True, "c": True, "d": True})
    assert m.should_ship(base, better_but_breaks_a) is False
    assert m.should_ship(base, better_but_breaks_a, max_regressions=1) is True
    assert m.should_ship(base, better_but_breaks_a, max_regressions=1, min_pass_rate=0.9) is False
    worse = results(m, {"a": True, "b": False, "c": False, "d": False})
    assert m.should_ship(base, worse, max_regressions=5) is False


def test_judge_agreement(m):
    assert m.judge_agreement([True, False, True, True], [True, False, False, True]) == 0.75
    with pytest.raises(ValueError):
        m.judge_agreement([True], [True, False])
