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
    # TODO: " ".join(text.lower().split())
    raise NotImplementedError


def grade_exact(output: str, expected: str) -> bool:
    # TODO: compare normalised strings.
    raise NotImplementedError


def grade_contains(output: str, expected: list[str]) -> bool:
    """True if every expected phrase appears in the output (after normalising both)."""
    # TODO
    raise NotImplementedError


def build_judge_prompt(question: str, output: str, rubric: str) -> str:
    """The prompt for an LLM judge. It must contain the question, the answer and the rubric,
    and ask for a final line "VERDICT: PASS" or "VERDICT: FAIL"."""
    # TODO: wrap each part in its own tags (<question>, <answer>, <rubric>) and end
    # with the instruction about the VERDICT line.
    raise NotImplementedError


VERDICT = re.compile(r"VERDICT:\s*(PASS|FAIL)\b", re.IGNORECASE)


def parse_verdict(text: str) -> bool:
    """Return True for PASS, False for FAIL, using the LAST verdict in the text.

    Raise ValueError if there is no verdict: an unparseable judge reply is an error, not a FAIL.
    """
    # TODO: VERDICT.findall(text) returns the captured words.
    raise NotImplementedError


def grade_with_judge(judge, question: str, output: str, rubric: str) -> bool:
    """judge is a callable(prompt: str) -> str, e.g. a thin wrapper around client.messages.create."""
    # TODO: parse_verdict(judge(build_judge_prompt(...)))
    raise NotImplementedError


def run_eval(cases: list[Case], system, judge=None) -> list[Result]:
    """Run every case through system(input) -> str and grade it.

    - If system raises, record a failed Result with error "ExceptionType: message" and keep going.
    - If grading raises (e.g. an unparseable judge reply), record a failed Result with
      error starting "grader: " and keep going.
    - An unknown grader name is a bug in the dataset: raise ValueError immediately.
    """
    # TODO: loop over cases. Check the grader name first, then call system in a
    # try/except, then grade in a second try/except. Dispatch on case.grader:
    # "exact" -> grade_exact, "contains" -> grade_contains,
    # "judge" -> grade_with_judge(judge, case.input, output, case.expected).
    raise NotImplementedError


def pass_rate(results: list[Result]) -> float:
    """Fraction of results that passed; 0.0 for an empty list."""
    # TODO
    raise NotImplementedError


def compare(baseline: list[Result], candidate: list[Result]) -> dict:
    """Compare two runs over the SAME cases.

    Returns {"regressions": [...], "fixes": [...], "delta": float}:
    regressions = case ids that passed in baseline but fail in candidate (sorted),
    fixes = the reverse (sorted), delta = pass_rate(candidate) - pass_rate(baseline).
    Raise ValueError if the two runs don't cover the same case ids.
    """
    # TODO: build {case_id: passed} dicts for both runs and compare their keys first.
    raise NotImplementedError


def should_ship(baseline: list[Result], candidate: list[Result], max_regressions: int = 0,
                min_pass_rate: float = 0.0) -> bool:
    """Ship gate: at most max_regressions regressions, overall pass rate not lower than
    baseline, and candidate pass rate >= min_pass_rate."""
    # TODO: reuse compare and pass_rate.
    raise NotImplementedError


def judge_agreement(judge_verdicts: list[bool], human_labels: list[bool]) -> float:
    """Fraction of cases where the LLM judge agrees with a human. Check this before trusting a judge.

    Raise ValueError if the lists differ in length or are empty.
    """
    # TODO
    raise NotImplementedError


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
