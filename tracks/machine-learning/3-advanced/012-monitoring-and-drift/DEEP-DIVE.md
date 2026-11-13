# 012 · Deep dive: Monitoring and drift

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small extension of `exercise/drift.py` you check with `uv run pytest 3-advanced/012-monitoring-and-drift`, usually after adding a test of your own to `test_lesson.py` (use the `m` and `production` fixtures, as the existing tests do).

Contents:
1. [Kinds of drift](#1-kinds-of-drift)
2. [PSI](#2-psi)
3. [The KS statistic](#3-the-ks-statistic)
4. [Effect size, not p-values](#4-effect-size-not-p-values)
5. [Performance monitoring](#5-performance-monitoring)
6. [Alert hygiene](#6-alert-hygiene)

---

## 1. Kinds of drift

### In terms of probabilities
A model learns P(y | X) from data drawn from P(X, y) = P(y | X) · P(X). Drift is any change in that joint distribution, and which factor changes decides what you can see:

| Kind | What changes | Visible without labels? | Example |
|---|---|---|---|
| Data drift (covariate shift) | P(X) | yes | a new marketing channel brings younger users |
| Label shift (prior shift) | P(y), with P(X \| y) fixed | partly, through the inputs and predicted scores | fraud rate doubles during a holiday |
| Concept drift | P(y \| X) | **no** | the same usage pattern now predicts churn because a competitor cut prices |
| Pipeline bug | the feature computation | yes, usually as a huge sudden shift | cents become euros; a join fails and fills zeros |

Data drift doesn't always hurt. If the model is right in the new region of input space, shifted inputs are fine. It hurts when traffic moves to where the model had little training data or where it was weak. That's why drift alerts start an investigation, not an automatic retrain.

### Shapes over time
- **Sudden**: a release, a policy change, a pipeline bug. Often the biggest and easiest to see.
- **Gradual**: user behaviour slowly evolving. Small per day, large per quarter. Compare against the training reference, not only against yesterday, or a slow drift never looks big.
- **Seasonal**: weekends, holidays, end of month. Not drift you should alert on. Compare like with like (this Monday vs a training-period Monday), or include seasonality in the reference.

### Pipeline bugs are the most common "drift"
In practice, a large share of real alerts are upstream data problems: a renamed column filled with defaults, a unit change, a timezone shift, a stuck sensor reporting the same value. Signs: a jump that is sudden, huge and on one or two features. In our runs, multiplying a standard-normal feature by 100 gave a PSI of about 4.7, and replacing it with all zeros about 8.3. The world doesn't change that fast. Check the pipeline before retraining (Check yourself, question 1).

### Gotcha: missing values vanish silently
`np.histogram` drops NaN values without warning. If 30% of a feature becomes NaN, the exercise's `psi` only sees the other 70%, which still look normal: in our run the PSI was about 0.1 and the status merely "warn", for a feature that had lost a third of its data. Track the missing rate as its own metric.

**Drill:** add `"missing"` to each `drift_report` entry: the live NaN fraction minus the reference NaN fraction. Compute `psi` and `ks_statistic` on the non-NaN values only (`x[~np.isnan(x)]`), and set the status to `"alert"` if the missing-rate difference exceeds `0.05`, whatever the PSI. Test with the `production` fixture: set 30% of live `x0` to NaN and assert `report["x0"]["status"] == "alert"` and `report["x0"]["missing"]` is close to 0.3, while the existing tests still pass.

---

## 2. PSI

### What it is mathematically
With reference bin fractions `e` and live fractions `a`:

```
PSI = Σ (a − e) · ln(a / e)
    = Σ a·ln(a/e) + Σ e·ln(e/a)
    = KL(a ‖ e) + KL(e ‖ a)
```

So PSI is the symmetrised Kullback–Leibler divergence (also called the Jeffreys divergence) between the binned distributions. Each term `(a − e)·ln(a/e)` is never negative, because `a − e` and `ln(a/e)` always have the same sign. PSI is 0 only when every bin matches.

For small differences, PSI ≈ Σ (a − e)² / e, which is a chi-square-style distance.

### How big is a shift, in PSI?
For a unit normal feature whose mean moves by δ standard deviations, with 10 decile bins, our runs (reference 20,000 rows, live 5,000) gave:

| Shift δ | PSI |
|---|---|
| 0.1 | 0.01 |
| 0.3 | 0.08 |
| 0.5 | 0.24 |
| 1.0 | 0.86 |

Roughly PSI ≈ δ² for small shifts (the exact Jeffreys divergence of two unit normals δ apart is δ²; binning loses a little). So the "0.1 / 0.25" rule of thumb corresponds to shifts of about a third and a half of a standard deviation.

### The noise floor
Even with no drift, finite samples give PSI > 0. For `B` bins, reference size `n_e` and live size `n_a`, the expected value under no drift is approximately

```
E[PSI] ≈ (B − 1) · (1/n_e + 1/n_a)
```

For the test's sizes (10 bins, 20,000 and 5,000 rows) that's 0.00225; our average over 200 runs was 0.0023. With only 200 live rows it's about 0.045, already half the warn threshold. Small windows need either fewer bins or higher thresholds.

### Design choices and gotchas
- **Bins come from the reference**, so `psi(e, a) ≠ psi(a, e)` for continuous data: the bins differ. In our run, normal(0, 1) vs normal(0, 3) gave 1.02 one way and 2.34 the other. Always pass the training (reference) sample first.
- **The epsilon clip** stops an empty bin from producing `ln(0)`, but it also sets a cap: one bin going from 10% to empty contributes `(0.0001 − 0.1)·ln(0.001)` ≈ 0.69. Choose `eps` consciously and keep it fixed so values stay comparable over time.
- **Ties**: a feature with many identical values (zeros, a default) produces duplicate quantiles. `np.unique` merges them, so you can get fewer than `bins` bins. That's correct, but it changes the noise floor.
- **Categorical features** need no bins: use each category's share directly, with an extra bucket for categories never seen in training.

**Drill:** add `psi_categorical(expected, actual, eps=1e-4)` for arrays of category labels: take the union of categories with `np.unique(np.concatenate([expected, actual]))`, compute each sample's share per category, clip at `eps`, and apply the same formula. Test that identical samples give 0, that it is symmetric (`psi_categorical(a, b) == pytest.approx(psi_categorical(b, a))`), and that a live sample in which a brand-new category takes 30% of the traffic gets `status(...) == "alert"`.

---

## 3. The KS statistic

### Definition
For samples with empirical CDFs `F_a` and `F_b`:

```
D = max over x of | F_a(x) − F_b(x) |
```

The maximum can only occur at an observed value, which is why the exercise evaluates both CDFs at the pooled points. Sorting dominates, so it's O((n + m) log(n + m)).

### Properties worth knowing
- **No bins, no parameters.** Unlike PSI there's nothing to choose.
- **Invariant to monotone transforms.** `ks_statistic(np.exp(a), np.exp(b))` equals `ks_statistic(a, b)`: it only depends on the ranks. Units and scaling don't matter.
- **Bounded in [0, 1]**, and directly readable: D = 0.1 means that at some threshold, the share of rows below it differs by 10 percentage points.
- **Most sensitive near the middle** of the distribution. A change confined to the far tails (say, the top 1% becoming extreme) barely moves the CDFs and gives a small D. If tails matter (fraud amounts, latencies), watch high quantiles directly.
- **Ties and discrete data** make the classical p-values conservative. The statistic itself is still fine.

### The noise floor and the critical value
For large samples, D exceeds

```
c(α) · √((n + m) / (n·m)),     c(α) = √(−ln(α/2) / 2)
```

with probability about α when nothing changed. c(0.05) ≈ 1.358. For 200,000 vs 200,000 rows that's 0.0043, which is why the tiny 0.03-sd shift in `test_big_data_makes_every_shift_significant` is "significant". For 500 vs 700 rows it's about 0.08.

### Related distances

| Measure | Units | Good for |
|---|---|---|
| KS statistic | probability (0 to 1) | a unit-free shape comparison |
| Wasserstein-1 (earth mover's) | the feature's own units | "the typical value moved by 0.5 standard deviations / €12" |
| PSI | none (a divergence) | the industry-standard dashboard number |
| Chi-square | none | categorical features |

`scipy.stats.ks_2samp` and `scipy.stats.wasserstein_distance` implement the first two.

**Drill:** add `ks_critical(n, m, alpha=0.05)` using the formula above. Test that `ks_critical`'s constant at `alpha=0.05` is about 1.358, and that over 400 seeds, two independent standard-normal samples of sizes 500 and 700 exceed `ks_critical(500, 700)` in between 1% and 10% of runs (we saw 3.5%: the asymptotic formula is slightly conservative at these sizes). Add a second test that `m.ks_statistic(np.exp(a), np.exp(b)) == m.ks_statistic(a, b)`.

---

## 4. Effect size, not p-values

### What a p-value answers
A test's p-value answers "if the two samples came from the same distribution, how surprising is a difference this large?". It does **not** say how large the difference is or whether it matters. With enough data, every real difference, however tiny, gets a tiny p-value. Production distributions are never exactly equal to training ones, so with big monitoring windows p-value alerts fire every day (Check yourself, question 3).

### The two questions, kept apart

| Question | Measure | Depends on sample size? |
|---|---|---|
| Is the change real, not noise? | p-value, or "above the noise floor" | yes, strongly |
| Is it big enough to matter? | PSI, KS D, Wasserstein, mean shift in sd | barely (only through noise) |

A sound alert needs both: an effect size above a threshold you chose, measured on enough rows that it isn't noise. Sections 2 and 3 give the noise floors.

### Choosing thresholds
- Start with the conventional values (PSI 0.1 / 0.25) and **calibrate on history**: replay past months, see which alerts would have fired, and check them against real incidents and against model performance.
- **Weight by importance.** A big shift in a feature the model barely uses matters less than a moderate one in its top feature. Use feature importance (permutation importance, lesson 005) to pick per-feature thresholds or to rank alerts.
- **Watch the model's output too.** PSI on the predicted scores ("prediction drift") summarises all input changes the model actually reacts to, in one number, without labels.

### Many features, many tests
Monitoring 200 features at a 5% false-alarm rate each means about 10 false alarms per check, even when nothing changed. Effect-size thresholds help; so does alerting on a summary (prediction drift, or the count of drifting important features) rather than paging per feature.

**Drill:** add `wasserstein(a, b)` for two samples of **equal** size, as `np.mean(np.abs(np.sort(a) - np.sort(b)))`. Test that it matches `scipy.stats.wasserstein_distance(a, b)` for two samples of 5,000, that shifting a standard-normal sample by 0.5 gives a value within 0.05 of 0.5 (it reports the shift in the feature's own units), and that it scales: `wasserstein(10 * a, 10 * b)` is `10 *` the original, unlike `m.ks_statistic`, which doesn't change.

---

## 5. Performance monitoring

### Labels arrive late
Concept drift only shows up when you compare predictions with outcomes. Outcome delays vary widely:

| Use case | When the label arrives |
|---|---|
| Ad click, search result click | seconds |
| Card fraud | days to weeks (chargebacks) |
| Churn | the end of a billing period or contract |
| Loan default | months to years |

Store each prediction with its ID, model version, timestamp and features, so the label can be joined later. Measure performance by **prediction time** (when the decision was made), not label time.

### Window size is a noise trade-off
Accuracy over a window of `w` rows has a standard error of about √(p(1 − p) / w). At p = 0.9:

| Window | Standard error | A drop you can reliably see |
|---|---|---|
| 100 | 0.030 | about 0.09 |
| 500 | 0.013 | about 0.04 |
| 5,000 | 0.004 | about 0.013 |

(Using three standard errors as "reliable".) Bigger windows detect smaller drops but later: the alert in `test_performance_alert_catches_concept_drift` fires at row 3112, 112 rows after the change, only because the drift was severe. A subtler drift with a 500-row window takes longer. Sequential methods such as CUSUM, which accumulate small deviations over time, detect gradual degradation faster than a fixed window.

### Watch the right metric
Accuracy hides problems on imbalanced data (lesson 003). Track the metric the business depends on (precision at your threshold, recall, calibration), per important segment (country, device, new vs returning users), since a drop in one segment can be invisible in the average.

### Feedback loops
Deployed models change the data they will later learn from. A fraud model blocks transactions, so you never learn whether they were fraud. A recommender only gets clicks on what it showed. Keep a small random holdout (no intervention, or random choices) if you need unbiased labels for monitoring and retraining.

**Drill:** add `consecutive: int = 1` to `first_performance_alert`: fire only when `consecutive` rolling windows **in a row** are below `baseline - tolerance`, and return the end (exclusive) of the last of them. With `consecutive=1` it must behave exactly as before. Test with the `production` fixture that `consecutive=1` returns 3112 (as the current function does) and `consecutive=100` returns 3211: each extra required window delays the alert by one row while filtering one-off dips.

---

## 6. Alert hygiene

### Every alert needs an owner and an action

| Signal | Severity | Action |
|---|---|---|
| Missing rate jumps, or PSI > 1 on an important feature | page | check upstream data; consider rolling back or pausing the model |
| PSI 0.25 to 1 on important features | ticket | investigate within days; compare segments |
| Prediction drift with stable inputs | ticket | check for upstream changes the inputs don't capture |
| Performance below baseline − tolerance | page or ticket by impact | retrain, roll back, or fall back to a rule |
| PSI 0.1 to 0.25 | dashboard only | trend watching |

An alert nobody can act on is noise, and noise trains people to ignore the page that matters.

### Fewer, better alerts
- **Hysteresis**: fire at one threshold and resolve at a lower one, so a value hovering around the threshold doesn't fire and resolve every hour.
- **Persistence**: require the condition for several checks in a row (section 5's drill).
- **Grouping**: one alert for "12 features drifted at 02:00" instead of 12 pages, which usually points at one upstream cause.
- **Runbooks**: link each alert to the steps: which dashboard, which upstream owners, how to roll back.

### Retraining is not the automatic answer
Retraining on drifted data helps with real-world change. It makes things worse when the "drift" is a bug (you learn the bug) or a temporary event (you overfit to it). Scheduled retraining (weekly, monthly) plus the full evaluation from lessons 003 and 008 before every promotion is safer than retraining triggered automatically by a drift alert.

**Drill:** add `alert_events(values, fire=0.25, clear=0.1)` that walks through a series of PSI values and returns a list of `("fire", i)` and `("resolve", i)` events: fire when not already firing and the value is `>= fire`; resolve when firing and the value is `< clear`. Test that `[0.05, 0.3, 0.2, 0.28, 0.05, 0.3]` gives `[("fire", 1), ("resolve", 4), ("fire", 5)]`: the dip to 0.2 at index 2 doesn't resolve, so index 3 doesn't fire a second time.

---

## Further reading
- [SciPy: `scipy.stats.ks_2samp`](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.ks_2samp.html)
- [SciPy: `scipy.stats.wasserstein_distance`](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.wasserstein_distance.html)
- [Google: Rules of Machine Learning](https://developers.google.com/machine-learning/guides/rules-of-ml)
- [Google SRE book: Monitoring distributed systems](https://sre.google/sre-book/monitoring-distributed-systems/)
- [Chip Huyen: Data distribution shifts and monitoring](https://huyenchip.com/2022/02/07/data-distribution-shifts-and-monitoring.html)
- [Gama et al., A survey on concept drift adaptation (ACM Computing Surveys, 2014)](https://doi.org/10.1145/2523813)

Back to [the lesson](README.md).
