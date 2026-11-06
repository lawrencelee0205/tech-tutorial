"""Lesson 008: a tiny eval harness: dataset, graders, pass rate, regression check, ship gate."""

import re
from dataclasses import dataclass

MODEL = "claude-opus-5-5"


@dataclass
class Case:
    id: str
    input: str
    expected: object  # str for "exact", list[str] for "contains", a rubric str for "judge"
    grader: str = "exact"


@dataclass
class Result:
    case_id: str
    passed: bool
    output: str | None
    error: str | None = None


def normalize(text: str) -> str:
    """Lowercase and collapse all whitespace to single spaces (and strip the ends)."""
    return " ".join(text.lower().split())


def grade_exact(output: str, expected: str) -> bool:
    return normalize(output) == normalize(expected)


def grade_contains(output: str, expected: list[str]) -> bool:
    """True if every expected phrase appears in the output (after normalising both)."""
    out = normalize(output)
    return all(normalize(phrase) in out for phrase in expected)


def build_judge_prompt(question: str, output: str, rubric: str) -> str:
    """The prompt for an LLM judge. It must contain the question, the answer and the rubric,
    and ask for a final line "VERDICT: PASS" or "VERDICT: FAIL"."""
    return (
        "You are grading an AI assistant's answer against a rubric.\n\n"
        f"<question>\n{question}\n</question>\n\n"
        f"<answer>\n{output}\n</answer>\n\n"
        f"<rubric>\n{rubric}\n</rubric>\n\n"
        "Think briefly about whether the answer meets every point of the rubric. "
        "Then end with exactly one final line: VERDICT: PASS or VERDICT: FAIL"
    )


VERDICT = re.compile(r"VERDICT:\s*(PASS|FAIL)\b", re.IGNORECASE)


def parse_verdict(text: str) -> bool:
    """Return True for PASS, False for FAIL, using the LAST verdict in the text.

    Raise ValueError if there is no verdict: an unparseable judge reply is an error, not a FAIL.
    """
    verdicts = VERDICT.findall(text)
    if not verdicts:
        raise ValueError("judge reply has no VERDICT line")
    return verdicts[-1].upper() == "PASS"


def grade_with_judge(judge, question: str, output: str, rubric: str) -> bool:
    """judge is a callable(prompt: str) -> str, e.g. a thin wrapper around client.messages.create."""
    return parse_verdict(judge(build_judge_prompt(question, output, rubric)))


def run_eval(cases: list[Case], system, judge=None) -> list[Result]:
    """Run every case through system(input) -> str and grade it.

    - If system raises, record a failed Result with error "ExceptionType: message" and keep going.
    - If grading raises (e.g. an unparseable judge reply), record a failed Result with
      error starting "grader: " and keep going.
    - An unknown grader name is a bug in the dataset: raise ValueError immediately.
    """
    graders = {"exact", "contains", "judge"}
    results = []
    for case in cases:
        if case.grader not in graders:
            raise ValueError(f"case {case.id}: unknown grader {case.grader!r}")
        try:
            output = system(case.input)
        except Exception as exc:
            results.append(Result(case.id, False, None, f"{type(exc).__name__}: {exc}"))
            continue
        try:
            if case.grader == "exact":
                passed = grade_exact(output, case.expected)
            elif case.grader == "contains":
                passed = grade_contains(output, case.expected)
            else:
                passed = grade_with_judge(judge, case.input, output, case.expected)
        except Exception as exc:
            results.append(Result(case.id, False, output, f"grader: {exc}"))
            continue
        results.append(Result(case.id, passed, output))
    return results


def pass_rate(results: list[Result]) -> float:
    """Fraction of results that passed; 0.0 for an empty list."""
    if not results:
        return 0.0
    return sum(r.passed for r in results) / len(results)


def compare(baseline: list[Result], candidate: list[Result]) -> dict:
    """Compare two runs over the SAME cases.

    Returns {"regressions": [...], "fixes": [...], "delta": float}:
    regressions = case ids that passed in baseline but fail in candidate (sorted),
    fixes = the reverse (sorted), delta = pass_rate(candidate) - pass_rate(baseline).
    Raise ValueError if the two runs don't cover the same case ids.
    """
    base = {r.case_id: r.passed for r in baseline}
    cand = {r.case_id: r.passed for r in candidate}
    if base.keys() != cand.keys():
        raise ValueError("runs cover different cases; comparing them is meaningless")
    return {
        "regressions": sorted(cid for cid in base if base[cid] and not cand[cid]),
        "fixes": sorted(cid for cid in base if not base[cid] and cand[cid]),
        "delta": pass_rate(candidate) - pass_rate(baseline),
    }


def should_ship(baseline: list[Result], candidate: list[Result], max_regressions: int = 0,
                min_pass_rate: float = 0.0) -> bool:
    """Ship gate: at most max_regressions regressions, overall pass rate not lower than
    baseline, and candidate pass rate >= min_pass_rate."""
    diff = compare(baseline, candidate)
    return (
        len(diff["regressions"]) <= max_regressions
        and diff["delta"] >= 0
        and pass_rate(candidate) >= min_pass_rate
    )


def judge_agreement(judge_verdicts: list[bool], human_labels: list[bool]) -> float:
    """Fraction of cases where the LLM judge agrees with a human. Check this before trusting a judge.

    Raise ValueError if the lists differ in length or are empty.
    """
    if not judge_verdicts or len(judge_verdicts) != len(human_labels):
        raise ValueError("need two non-empty lists of the same length")
    return sum(j == h for j, h in zip(judge_verdicts, human_labels)) / len(human_labels)


if __name__ == "__main__":
    import anthropic
    from dotenv import load_dotenv

    load_dotenv()
    client = anthropic.Anthropic()

    def call(prompt: str, system: str) -> str:
        response = client.messages.create(
            model=MODEL, max_tokens=4096, system=system, output_config={"effort": "low"},
            messages=[{"role": "user", "content": prompt}],
        )
        if response.stop_reason != "end_turn":
            raise RuntimeError(f"stop_reason={response.stop_reason}")
        return "".join(b.text for b in response.content if b.type == "text")

    cases = [
        Case("capital", "Capital of France? One word.", "Paris"),
        Case("http-404", "What does HTTP 404 mean? One short sentence.", ["not found"], "contains"),
        Case("idempotency", "Explain idempotency in two sentences.",
             "Says repeating the operation has the same effect as doing it once; mentions retries or PUT/DELETE.",
             "judge"),
    ]
    results = run_eval(cases, lambda q: call(q, "Answer concisely."), judge=lambda p: call(p, "You are a strict grader."))
    for r in results:
        print(("PASS" if r.passed else "FAIL"), r.case_id, r.error or "")
    print(f"pass rate: {pass_rate(results):.0%}")
