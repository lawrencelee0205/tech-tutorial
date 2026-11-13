# 008 · Evaluations

> Track: `ai-engineering` · Level: intermediate · Time: ~25 min

## Why it matters (2 min)
Every lesson so far ended with "measure it". Evals are how. Without them, every prompt tweak, model swap or retrieval change is a guess, and regressions reach users before you notice. Deciding what "good" means for your feature, writing cases that catch real failures, and deciding when a number is good enough to ship are among the most valuable and least automatable skills in AI engineering.

## Core concepts (8–10 min)

**An eval is a test suite for a probabilistic system:** a dataset of inputs, a grader per case, and a score you track over time.

```
dataset (cases) ──► system under test ──► outputs ──► graders ──► pass rate ──► compare to baseline ──► ship?
```

**Graders, cheapest and most reliable first:**

| Grader | Use for | Watch out for |
|---|---|---|
| Exact match (after normalising) | Labels, IDs, numbers | Too strict for free text |
| Contains / regex / code checks | Required facts, JSON fields, "cites a source" | Passes answers that contain the words but are wrong |
| **LLM judge** with a rubric | Tone, completeness, faithfulness to sources | Costs money; can be biased or inconsistent; needs checking against humans |

Use code-based graders wherever you can, and save the judge for what code can't check. Give the judge a specific rubric (not "is this good?"), ask for brief reasoning *before* the verdict, and parse a fixed `VERDICT:` line. An unparseable judge reply is an **error**, not a silent FAIL, or a broken judge would look like a broken system.

**Trust the judge only after measuring it.** Label 30–50 outputs yourself, run the judge on them, and compute agreement. If it agrees with you 70% of the time, every score it produces carries that noise.

**Where cases come from.** Real traffic (anonymised), past bugs (every production failure becomes a case), and deliberate edge cases (empty input, other languages, injection attempts, "I don't know" questions). Start with 20–50 good cases. That beats 1,000 synthetic ones nobody has read.

**Compare runs, not just scores.** "Pass rate went from 80% to 82%" can hide 5 fixes and 3 new regressions. List the cases that flipped. A **ship gate** in CI turns this into policy: no regressions on critical cases, no drop in overall pass rate, above a floor.

**Noise is real.** Outputs vary between runs. Small datasets swing several points by chance, so run the eval more than once before celebrating a 2% gain, and keep a hold-out set you don't tune against, or you'll overfit your prompt to the eval.

## Hands-on (10–15 min)
Implement the TODOs in `exercise/evals.py`:

1. `normalize`, `grade_exact` and `grade_contains`.
2. `build_judge_prompt`, `parse_verdict` (the last verdict wins; none is an error) and `grade_with_judge` (the tests use a fake judge).
3. `run_eval`: keep going when the system or the grader fails, and record why.
4. `pass_rate`, `compare`, `should_ship` and `judge_agreement`.

```bash
cd tracks/ai-engineering
uv run pytest 2-intermediate/008-evaluations
```

**Try it live (optional):** `uv run python 2-intermediate/008-evaluations/exercise/evals.py` runs three cases against the real model, with a real judge.

## Check yourself
1. A prompt change takes the pass rate from 78% to 80%. Ship it?
2. Why must an unparseable judge response be recorded as an error rather than a FAIL?
3. You use the same model as both the system and the judge. What risk does that add, and how do you check for it?

<details>
<summary>Answers</summary>

1. Not on that number alone. Look at `compare`: which cases regressed? Are any critical? Is +2% bigger than run-to-run noise (run it again)? Did it improve on the hold-out set too? Ship if there are no critical regressions and the gain holds up.
2. A FAIL claims the system was wrong. A parse failure means the *measuring instrument* broke. Mixing them hides grader bugs and makes scores drift for reasons unrelated to the system.
3. Self-preference: a model tends to rate its own style highly and can share the same blind spots. Measure judge agreement against human labels, and consider a different model or a stricter rubric for the judge.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (code-based graders, LLM judges, judge agreement and kappa, dataset sources, comparing runs and ship gates, noise and hold-out sets), each with a drill
- [Define success criteria and build evaluations](https://platform.claude.com/docs/en/test-and-evaluate/develop-tests)
- [Your AI product needs evals (Hamel Husain)](https://hamel.dev/blog/posts/evals/)

## Next
→ [009 · Agent loops](../../3-advanced/009-agent-loops/)
