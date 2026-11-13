# 012 · Monitoring and drift

> Track: `machine-learning` · Level: advanced · Time: ~30 min

## Why it matters (2 min)
A deployed model starts decaying on day one. Users change, products change, an upstream team renames a field or switches cents to euros. Unlike a crashed service, a drifting model keeps returning HTTP 200 with confident, increasingly wrong answers. Deciding what to monitor, which threshold deserves a page at 3 a.m., and when "statistically significant" just means "we have a lot of rows" is judgment that stays with you.

## Core concepts (8–10 min)

**Two kinds of drift:**

| | What changes | Example | Visible in inputs? | How you detect it |
|---|---|---|---|---|
| **Data drift** (covariate shift) | the distribution of X | new marketing channel brings younger users | yes | compare live feature distributions to the training reference |
| **Concept drift** | the relationship X → y | a competitor's price cut means the same usage pattern now predicts churn | **no** | monitor model performance against labels (which arrive late) |

Plus the most common one in practice: **pipeline bugs** (a null-filled column, a unit change). They look like sudden, huge data drift.

**PSI (Population Stability Index).** Bin the reference by its deciles, measure what fraction of live data lands in each bin, and sum `(a − e)·ln(a/e)`. Each bin should hold 10% of the traffic; PSI grows as traffic piles up in some bins and leaves others.

| PSI | Usual reading |
|---|---|
| < 0.1 | stable |
| 0.1 – 0.25 | moderate shift: investigate (warn) |
| > 0.25 | major shift: alert, check the pipeline, consider retraining |

**KS statistic.** The largest gap between the two empirical CDFs (0 = identical, 1 = no overlap). Threshold-free and binning-free.

**Effect size, not p-values.** `ks_2samp` also gives a p-value, but with 200,000 rows a meaningless 0.03-standard-deviation shift is "significant at p < 10⁻⁶". Monitoring on p-values pages you forever. Alert on the size of the change (PSI, KS statistic), with thresholds tuned to what actually hurt the model before.

**Performance monitoring.** The only way to see concept drift is to compare predictions with what actually happened: rolling accuracy (or precision/recall) over windows, alerting when it falls below baseline minus a tolerance. Labels often arrive days or weeks later, so it's slow, which is why you watch input drift too: a cheap early warning.

```
inputs ──► [drift report: PSI/KS per feature] ──► warn/alert   (fast, misses concept drift)
predictions + late labels ──► [rolling accuracy] ──► alert     (slow, catches everything that hurts)
```

**Alert hygiene.** Every alert should have an owner and an action (check upstream, retrain, roll back). Too many low-value alerts and the real one gets ignored.

## Hands-on (10–15 min)
Implement `exercise/drift.py`:

1. `psi` (quantile bins, epsilon clipping), `ks_statistic` (checked against scipy).
2. `status` and `drift_report`.
3. `rolling_accuracy` and `first_performance_alert`.

The tests simulate a model whose world changes at row 3000 while its inputs stay identical: the drift report says "all ok", and only the performance monitor catches it.

```bash
cd tracks/machine-learning
uv run pytest 3-advanced/012-monitoring-and-drift
```

## Check yourself
1. PSI on `monthly_spend` jumps from 0.02 to 4.1 overnight. Model retrain, or something else first?
2. Why is the input-drift report useless against concept drift?
3. Your nightly KS test flags 18 of 20 features with p < 0.01, every night, while accuracy is fine. What's going on and what do you change?

<details>
<summary>Answers</summary>

1. Something else first. A jump that sudden and large is usually a pipeline bug (unit change, a default value, a renamed column), not the world changing overnight. Check upstream data; retraining on broken data would bake the bug in.
2. Concept drift changes P(y | X), not P(X). The inputs look exactly like training data; only the right answer for them changed, and you can only see that with labels.
3. Large samples make tiny, harmless differences statistically significant. Switch to effect-size thresholds (PSI/KS statistic), calibrated against past incidents, and prioritise features the model actually depends on.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (kinds of drift, PSI, the KS statistic, effect size vs p-values, performance monitoring, alert hygiene), each with a drill
- [Evidently AI: data drift explained](https://www.evidentlyai.com/ml-in-production/data-drift)
- [Google: ML monitoring (Rules of ML, "monitor your models")](https://developers.google.com/machine-learning/guides/rules-of-ml)
- [Chip Huyen: data distribution shifts and monitoring](https://huyenchip.com/2022/02/07/data-distribution-shifts-and-monitoring.html)

## Next
That's the end of the machine-learning track: from numpy arrays to a monitored model in production. Pick a real dataset you care about and take it through every step, honest evaluation included. See [ROADMAP.md](../../../../ROADMAP.md) for other tracks.
