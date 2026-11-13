# 008 · Deep dive: Evaluations

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/evals.py` you can check with `uv run pytest 2-intermediate/008-evaluations` (run from `tracks/ai-engineering`). Put your new tests in a `test_drills.py` next to `test_lesson.py`: the shared `load` fixture works there too. Drills use fake systems and fake judges, so no API key is needed. Run them without `--solution`, since the reference solution doesn't have your extensions.

Contents:
1. [Code-based graders](#1-code-based-graders)
2. [LLM judges](#2-llm-judges)
3. [Trusting the judge: agreement and kappa](#3-trusting-the-judge-agreement-and-kappa)
4. [Where cases come from](#4-where-cases-come-from)
5. [Comparing runs and ship gates](#5-comparing-runs-and-ship-gates)
6. [Noise, repeats and hold-out sets](#6-noise-repeats-and-hold-out-sets)

---

## 1. Code-based graders

### Why code first
A code grader is free, instant, deterministic and never drifts. If a property *can* be checked in code, check it there, and spend judge calls only on what can't. Most features have more code-checkable properties than people expect.

| Property | Code check |
|---|---|
| A label, ID or number | `grade_exact` after normalizing |
| Required facts | `grade_contains`, or a regex per fact |
| Valid JSON with the right fields | `json.loads` plus a schema check (lesson 004) |
| Cites at least one retrieved source | lesson 007's `unknown_citations` |
| Says "I don't know" when it should | exact compare against your fixed sentence |
| Length limits, language, no URLs, no PII | `len`, a language detector, lesson 010's `check_output` |
| A tool call with the right arguments | compare `block.name` and `block.input` |

### Normalizing well
`normalize` lowercases and collapses whitespace. Real outputs need a bit more, but each rule should exist because a real case needed it:
- Strip trailing punctuation: "Paris." vs "Paris".
- Unicode normalization (`unicodedata.normalize("NFKC", s)`) so full-width digits and odd spaces compare equal.
- Numbers: compare as numbers with a tolerance, not as strings ("1,000" vs "1000.0").

Over-normalizing is a bug too. If you strip all punctuation, "C" and "C#" become the same answer.

### The weakness of "contains"
`grade_contains` passes "Refunds don't take 5 to 10 business days" for the expected phrase "5 to 10 business days". It's a necessary-but-not-sufficient check. Pair it with a negative list (phrases that must *not* appear), or move that case to a judge.

### Structure the output to make grading easy
If you control the prompt, ask for output that's easy to check: a final `ANSWER:` line, JSON via structured outputs, or a fixed refusal sentence. You get cheaper, more reliable graders, and the same structure usually helps downstream code too.

**Drill:** add `grade_number(output: str, expected: float, tol: float = 1e-6) -> bool`. It finds the *last* number in the output (allow a leading minus, commas as thousands separators and a decimal point), parses it and compares within `tol`. Wire it into `run_eval` as grader `"number"`, and test: `"The total is 1,234.5"` vs `1234.5` passes, `"about 12"` vs `13` fails, and `"no idea"` records a `grader: ` error instead of crashing. (Don't name it `"regex"`: a lesson test relies on `"regex"` being unknown.)

---

## 2. LLM judges

### What a judge is for
Use a judge for properties code can't check: faithfulness to sources, completeness against a rubric, tone, whether an explanation is correct. A judge is a model call that returns a verdict, so it inherits every problem of model calls: cost, latency, variance and bias.

### Writing a good judge prompt

| Do | Why |
|---|---|
| Give a specific, checkable rubric ("mentions retries; says repeating has the same effect") | "Is this good?" produces inconsistent, lenient verdicts |
| Give a reference answer when you have one | Grading against a reference is easier and more consistent than grading from scratch |
| Ask for brief reasoning *before* the verdict | The verdict can then depend on the reasoning, not the other way round |
| Use a binary verdict (PASS/FAIL) | 1–10 scales drift and cluster; binary verdicts are easier to calibrate against humans |
| Grade one property per judge call | One overloaded rubric hides which property failed |
| Wrap each input in its own tags | The answer being graded may contain text that looks like instructions |

`build_judge_prompt` follows this pattern, and `parse_verdict` takes the *last* verdict, because a judge often restates the format ("I must answer VERDICT: PASS or VERDICT: FAIL") before deciding.

### Getting a verdict reliably
A regex on a `VERDICT:` line is simple and works with any model. Alternatives:
- **Structured outputs** (`output_config.format` with a JSON schema such as `{"reasoning": str, "verdict": "PASS" | "FAIL"}`) guarantee a parseable reply.
- **A tool the judge must call.** Note that on `claude-opus-5-5` you can't *force* a tool with `tool_choice` `{"type": "tool"}` or `{"type": "any"}`; it returns a 400. Use `"auto"` with an instruction, or structured outputs instead.

### Judge settings
The lesson's live demo calls the judge with `output_config={"effort": "low"}`. For a simple rubric that's a sensible cost choice, but measure it: section 3's agreement check is how you know whether a cheaper judge setting (or a cheaper model) still agrees with humans.

### Known biases
- **Self-preference:** a model tends to rate outputs in its own style highly.
- **Verbosity:** longer answers look more thorough.
- **Position:** in pairwise "A or B?" comparisons, judges favor one position. Run both orders and only count consistent wins.
- **Leniency:** judges tend to pass borderline answers unless the rubric says what failing looks like.

**Drill:** add an optional `reference: str | None = None` parameter to `build_judge_prompt` (keep the existing positional parameters). When given, include it in its own `<reference>` tags before the rubric and tell the judge to compare the answer to it. Test that the prompt contains `<reference>` only when a reference is passed, and that the existing `test_judge_prompt_contains_parts` still passes.

---

## 3. Trusting the judge: agreement and kappa

### Agreement isn't enough
`judge_agreement` gives the share of cases where judge and human agree. It's easy to read, but it flatters judges on imbalanced data. If 90% of outputs are good, a "judge" that always says PASS agrees 90% of the time and is useless.

**Cohen's kappa** corrects for agreement you'd get by chance:

```
p_o = observed agreement
p_e = P(judge PASS) × P(human PASS) + P(judge FAIL) × P(human FAIL)
kappa = (p_o − p_e) / (1 − p_e)
```

| kappa | Common reading (Landis and Koch's labels) |
|---|---|
| ≤ 0 | No better than chance |
| 0.41–0.60 | Moderate |
| 0.61–0.80 | Substantial |
| > 0.80 | Almost perfect |

Example: judge `[P, P, P, P, P, P, P, P, P, F]` and human `[P, P, P, P, P, P, P, P, F, P]`. Agreement is 80%, yet kappa is about −0.11: worse than chance, because both say PASS 90% of the time and they disagree on the two cases that matter.

### Look at the confusion matrix
Beyond one number, count the four cells: judge PASS/human PASS, judge PASS/human FAIL (the judge lets bad answers through), judge FAIL/human PASS (false alarms), judge FAIL/human FAIL. For a ship gate, false passes are usually the costly cell. Fix them by tightening the rubric with the failures you found.

### The labeling process
- Label 30–50 outputs yourself *before* reading the judge's verdicts, so its reasoning doesn't anchor you.
- Include deliberately bad outputs, or you can't measure false passes.
- If two humans disagree often, the rubric is ambiguous. Fix the rubric before blaming the judge.
- Re-check agreement when you change the judge prompt, judge model or effort level.

**Drill:** add `cohens_kappa(judge_verdicts: list[bool], human_labels: list[bool]) -> float` with the same input validation as `judge_agreement`. When `p_e == 1` (both always say the same single label), return 1.0 if they agree everywhere, else 0.0. Test: `[True, False, True, True]` vs `[True, False, False, True]` gives 0.5, and the 10-case example above gives about −0.111 (`pytest.approx(-1/9)`).

---

## 4. Where cases come from

### Sources, in order of value

| Source | Strength | Watch out for |
|---|---|---|
| Production failures | Real, and they already hurt someone | Anonymize first; tag them as regressions |
| Sampled real traffic | Matches what users actually ask | PII; skewed toward easy, common questions |
| Deliberate edge cases | Empty input, other languages, injection attempts, unanswerable questions | Written by you, so they reflect your blind spots |
| Model-generated cases | Fast and cheap at scale | Read them; they're often easier and more uniform than real traffic |

Twenty to fifty cases you have read beat a thousand you haven't. Grow the set every time something breaks.

### Make the dataset a file
Keep cases in version control as JSON Lines: one case per line, easy to diff and review.

```json
{"id": "refund-window", "input": "How long do refunds take?", "expected": ["5 to 10 business days"], "grader": "contains", "tags": ["billing", "critical"]}
{"id": "no-answer-sla", "input": "What's your uptime SLA?", "expected": "I don't know based on the available documents.", "grader": "exact"}
```

- **Stable IDs.** `compare` matches runs by `case_id`; renaming a case looks like one regression and one fix.
- **Tags.** Group pass rates by tag (billing, injection, multilingual). An overall 90% can hide 50% on one tag.
- **Mark critical cases.** Some failures block a release on their own (section 5).
- **Review dataset changes like code.** Editing an expected answer changes every score after it.

### Validate the dataset itself
An unknown grader name, a duplicate ID or a `"contains"` case whose `expected` is a string (so `grade_contains` iterates over characters) are dataset bugs. `run_eval` raises on unknown graders for this reason: a broken dataset should fail loudly, not score 0.

**Drill:** add `load_cases(lines: list[str]) -> list[Case]` that parses JSON Lines (skip blank lines), builds a `Case` from `id`, `input`, `expected` and `grader` (default `"exact"`), and raises `ValueError` for a duplicate `id`, an unknown grader, or a `"contains"` case whose `expected` isn't a list. Test with the two lines above (ignore extra keys like `tags`) plus one bad line for each error.

---

## 5. Comparing runs and ship gates

### Diff, don't just score
`compare` returns regressions and fixes, not just a delta. A +2% change made of 5 fixes and 3 regressions is a different decision from +2% made of 2 fixes, especially if a regression is on a critical case. Always read the flipped cases, and their outputs, before deciding.

### What a CI gate looks like
`should_ship` encodes policy: few regressions, no overall drop, a floor. In CI it becomes a job that runs on changes to prompts, model IDs, retrieval settings or the dataset:

```yaml
# .github/workflows/evals.yml (sketch)
on:
  pull_request:
    paths: ["prompts/**", "app/llm/**", "evals/**"]
jobs:
  eval:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v6
      - run: uv run python -m evals.run --baseline main --candidate HEAD   # your script
        env:
          ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
```

Practical points:
- **Cache the baseline.** Re-running `main` on every PR doubles the cost. Store its results per commit and reuse them, but re-run when the dataset changes, since `compare` refuses different case sets.
- **Budget the eval.** Eval runs are bulk, non-interactive work, so the Batches API (50% off, lesson 011) suits nightly full runs. Keep a small, fast subset for every PR.
- **Separate system errors from failures.** `run_eval` records an exception as a failed `Result` with an `error`. If a candidate "regresses" because of timeouts, that's an infrastructure problem; report error counts next to pass rates.

### Gate design trade-offs

| Gate | Catches | Risk |
|---|---|---|
| No drop in pass rate | Broad regressions | Noise blocks good changes (section 6) |
| Max regressions = 0 | Any flipped case | Flaky cases block everything |
| Critical cases must pass | The failures that hurt most | Needs someone to own the critical list |
| Pass rate floor | Slow drift across many small changes | Arbitrary unless tied to a product decision |

**Drill:** add a `critical: frozenset[str] = frozenset()` parameter to `should_ship`. A regression on any critical case ID blocks shipping even if `max_regressions` would allow it. Test with the lesson's `better_but_breaks_a` example: `max_regressions=1` ships, but `max_regressions=1, critical=frozenset({"a"})` doesn't, and `critical=frozenset({"c"})` still does.

---

## 6. Noise, repeats and hold-out sets

### How big is "noise"?
A pass rate over n cases has sampling error. A quick way to see it is the **Wilson score interval** for k passes out of n:

```python
import math

def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Approximate 95% confidence interval for a pass rate k/n."""
    p = k / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return center - margin, center + margin
```

`wilson(8, 10)` is roughly `(0.49, 0.94)`. Eight out of ten tells you very little. `wilson(40, 50)` is roughly `(0.67, 0.89)`, and moving to 41/50 shifts it only slightly. A 2-point gain on 50 cases is well inside the noise.

This interval treats each case as an independent coin flip, which is only roughly true. Treat it as a sanity check, not a proof.

### Two kinds of variance
1. **Dataset sampling:** which cases you happened to pick. More cases shrink it.
2. **Run-to-run:** the same case can pass once and fail once. Repeats shrink it.

To measure the second, run each case several times and look at its pass *fraction*. Cases that sit at 40–60% are flaky: the prompt is ambiguous for them, or the grader is borderline. They're the best cases to read, and the worst ones for a zero-regression gate.

### Paired comparisons
Baseline and candidate run on the *same* cases, so compare case by case (that's what `compare` does). If one change has many more fixes than regressions across repeated runs, that's stronger evidence than two pass rates whose intervals overlap.

### Hold-out sets
Every time you tweak a prompt to fix a failing eval case, the eval becomes a bit less of a test and a bit more of a training set. Keep a hold-out set you don't look at while iterating, and run it only before shipping. If the main set improves and the hold-out set doesn't, you overfit.

**Drill:** add `pass_fractions(cases, system, runs: int, judge=None) -> dict[str, float]` that calls `run_eval` `runs` times and returns each case's share of passing runs. Test it with a fake system that alternates answers between calls (keep a counter in a closure), so one case passes exactly half the time, and assert that case's fraction is 0.5 while a stable case is 1.0. Then add `wilson` from above and test that `wilson(8, 10)` is approximately `(0.490, 0.943)`.

---

## Further reading
- [Define success criteria and build evaluations (Claude docs)](https://platform.claude.com/docs/en/test-and-evaluate/develop-tests)
- [Structured outputs (Claude docs)](https://platform.claude.com/docs/en/build-with-claude/structured-outputs)
- [Batch processing (Claude docs)](https://platform.claude.com/docs/en/build-with-claude/batch-processing)
- [Your AI product needs evals (Hamel Husain)](https://hamel.dev/blog/posts/evals/)
- [Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena (Zheng et al.)](https://arxiv.org/abs/2306.05685)

Back to [the lesson](README.md).
