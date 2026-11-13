# 004 · Deep dive: Logistic regression and classification

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/logreg.py` (or a new test in `test_lesson.py`, using the `m` and `data` fixtures) that you can check with `uv run pytest 1-beginner/004-logistic-regression-and-classification`.

Contents:
1. [The sigmoid and log-odds](#1-the-sigmoid-and-log-odds)
2. [Log loss](#2-log-loss)
3. [The gradient and training](#3-the-gradient-and-training)
4. [Numerical stability](#4-numerical-stability)
5. [The decision threshold](#5-the-decision-threshold)

---

## 1. The sigmoid and log-odds

### Odds, log-odds, probability
For a probability p, the **odds** are p / (1 − p) and the **log-odds** (the logit) are log(p / (1 − p)). The three are different scales for the same thing:

| p | odds | log-odds |
|---|---|---|
| 0.5 | 1 | 0 |
| 0.75 | 3 | 1.10 |
| 0.9 | 9 | 2.20 |
| 0.99 | 99 | 4.60 |
| 0.01 | 1/99 | −4.60 |

Logistic regression models the log-odds as linear: `log(p / (1 − p)) = z = X @ w + b`. The sigmoid is just the inverse of the logit:

```
σ(z) = 1 / (1 + e^(−z))        logit(σ(z)) = z
```

### Properties you'll use
```
σ(0) = 0.5
σ(−z) = 1 − σ(z)                   # symmetric around (0, 0.5)
σ'(z) = σ(z) · (1 − σ(z))          # largest at z = 0, where it is 0.25
```

The derivative is tiny when |z| is large. That's the "saturation" that slows neural nets with sigmoid hidden layers, and one reason they moved to ReLU (lesson 007).

### Reading the weights
Because the model is linear in log-odds, a weight has an exact meaning: increasing `x_j` by 1 (others fixed) adds `w_j` to the log-odds, which **multiplies the odds by e^(w_j)**. With the test data's true `w = [2, −1]`, one unit more of `x0` multiplies the odds of class 1 by e² ≈ 7.4. It does **not** add a fixed amount to the probability: the change in p depends on where you start on the curve.

### More than two classes
Softmax generalizes the sigmoid to k classes: one score `z_c` per class, and

```
P(class c) = e^(z_c) / Σ_k e^(z_k)
```

With two classes and scores `(0, z)`, softmax gives exactly `σ(z)` for the second class. That's why the README says logistic regression is the last layer of most classifiers, LLMs included: an LLM's final layer is a softmax over its vocabulary.

**Drill:** add `logit(p)` to `exercise/logreg.py`. Test that `m.logit(m.sigmoid(z))` matches `z` for `z = np.linspace(-10, 10, 21)` (use `atol=1e-9`). Then, after `w, b, _ = m.fit(X, y)` on the `data` fixture, check the odds rule: for a point `x` and `x + [1, 0]`, the ratio of their odds `p / (1 − p)` equals `np.exp(w[0])`.

---

## 2. Log loss

### Where it comes from
Treat each label as a coin flip with probability `p_i` of landing 1. The likelihood of the observed labels is `Π p_i^(y_i) (1 − p_i)^(1 − y_i)`. Taking −log and averaging gives the log loss:

```
L = −(1/n) Σ [ y_i log p_i + (1 − y_i) log(1 − p_i) ]
```

So minimizing log loss is maximum likelihood, just as MSE was for Gaussian noise in lesson 002. For each row only one term survives: the loss is −log of the probability the model gave to the **true** label.

### Why not MSE?
- With a sigmoid inside, MSE is **not convex** in `w`, so gradient descent can stall on flat regions.
- MSE caps the penalty for a confident mistake at 1. Log loss grows without bound: p = 0.01 for a true positive costs 4.6, and p = 1e-6 costs 13.8.
- Log loss is convex in `w` for logistic regression, so there is one minimum (or a direction of endless improvement, see section 3).

### What a good value looks like
Log loss has no universal scale, so compare against the **prevalence baseline**: always predict `π = mean(y)`. Its loss is the entropy

```
H(π) = −π log π − (1 − π) log(1 − π)
```

That is log 2 ≈ 0.693 at π = 0.5, but only about 0.199 at π = 0.05. A loss of 0.25 is good on balanced data and worse than useless on 5% positives.

| Metric | Measures | Use |
|---|---|---|
| Log loss | quality of probabilities, punishes confident errors | training objective, comparing calibrated models |
| Brier score `mean((p − y)²)` | quality of probabilities, bounded in [0, 1] | easier to explain; `sklearn.metrics.brier_score_loss` |
| ROC-AUC (lesson 003) | ranking only | ignores calibration entirely |

### Gotcha: clipping hides confident errors
`log_loss` clips p to `[eps, 1 − eps]`, so a single row can cost at most −log(1e-12) ≈ 27.6. That keeps the number finite but means a model that is infinitely wrong looks only "very wrong". A second trap: in float32, `1 − 1e-12` rounds to exactly 1.0, so the clip does nothing on the high side. Use an `eps` near the dtype's resolution (`np.finfo(np.float32).eps` is about 1.2e-7) or compute the loss from logits (section 4).

**Drill:** add `baseline_log_loss(y)` that returns `H(mean(y))`. Test that it equals `m.log_loss(y, np.full(len(y), y.mean()))`, and that the fitted model on the `data` fixture beats it. Then add a test that `m.log_loss(np.array([1]), np.array([0.0]))` equals `-np.log(1e-12)`, to pin down the clip.

---

## 3. The gradient and training

### Deriving it in three lines
For one row, write `z = w·x + b` and `p = σ(z)`. The loss is `ℓ = −[y log p + (1 − y) log(1 − p)]`. Then

```
∂ℓ/∂p = −y/p + (1 − y)/(1 − p)
∂p/∂z = p(1 − p)
∂ℓ/∂z = (∂ℓ/∂p)(∂p/∂z) = −y(1 − p) + (1 − y)p = p − y
```

The `p(1 − p)` from the sigmoid cancels exactly. Averaging over rows and applying `∂z/∂w = x`:

```
dw = (1/n) Xᵀ (p − y)        db = (1/n) Σ (p − y)
```

It's the same form as linear regression, without the 2. This cancellation is why sigmoid + log loss (and softmax + cross-entropy) are always paired.

### What the optimum says
At the minimum the gradient is zero, so:
- `Σ (p_i − y_i) = 0`: the average predicted probability equals the observed positive rate. Logistic regression with an intercept is **calibrated on average** on its training data.
- `Σ x_ij (p_i − y_i) = 0` for every feature j: the residuals are uncorrelated with each feature.

### Separable data: weights run away
If a line separates the classes perfectly, scaling `w` up always lowers the loss (every p moves closer to 0 or 1), so there is no finite minimum. Gradient descent keeps growing ‖w‖ forever, slowly, and probabilities become extreme. Fixes:
- **L2 regularization**: add `(λ/2)‖w‖²` to the loss and `λw` to `dw`. scikit-learn's `LogisticRegression` does this by default with `C = 1.0`, where `C` is the **inverse** of the strength. The test uses `C=1e6` to switch it off in practice.
- Early stopping (lesson 008).

### Faster solvers
Gradient descent uses only the slope. The Hessian of the log loss is

```
H = (1/n) X̃ᵀ S X̃,    S = diag(p_i (1 − p_i))
```

Newton's method (`w ← w − H⁻¹ ∇L`, also called IRLS for this model) converges in a handful of steps on small d. scikit-learn's default solver, `lbfgs`, approximates the curvature from recent gradients and is the usual choice.

Because p(1 − p) ≤ 1/4, the Hessian is never larger than `(1/4n) X̃ᵀX̃`. So any `lr < 2 / L` with `L = λ_max(X̃ᵀX̃ / n) / 4` is guaranteed to decrease the loss. On standardized data L is around 0.25, so steps up to about 8 are safe, much larger than in lesson 002. That's why `fit` gets away with `lr=0.5`.

**Drill:** add two tests. First, after `m.fit` on the `data` fixture, assert `abs(p.mean() - y.mean()) < 1e-3` and `np.allclose(X.T @ (p - y) / len(y), 0, atol=1e-3)`. Second, build separable data (`np.r_[rng.normal(size=(50, 2)) + 3, rng.normal(size=(50, 2)) - 3]` with labels 1 then 0), and assert `np.linalg.norm(w)` after `m.fit(..., epochs=2000)` is larger than after `epochs=500`. Then add an `l2: float = 0.0` argument to `gradients` and `fit`, and show the norm stops growing when `l2=0.1`.

---

## 4. Numerical stability

### What overflows, and where
float64 holds numbers up to about 1.8e308, so `np.exp(z)` overflows for z above about 709.8. In float32 the limit is about 88.7. Logits that large are rare from a sane model but common from a diverging one, or from an un-standardized feature in the millions.

| Expression | Breaks when | Result |
|---|---|---|
| `1 / (1 + np.exp(-z))` | z < −709 | overflow warning; the value is still correct (0.0) |
| `np.exp(z) / (1 + np.exp(z))` | z > 709 | `inf / inf` = `nan` |
| `np.log(p)` | p rounds to 0 | `-inf`, and the loss is `inf` |
| `np.log(1 - p)` | p rounds to 1 (z > ~37 in float64) | `-inf` |

The exercise's two-branch `sigmoid` makes `exp` see only non-positive numbers, so it can underflow to 0 (harmless) but never overflow. `scipy.special.expit` is a ready-made stable sigmoid.

### Never go through p if you can avoid it
The log loss can be written straight from the logit z, using `log σ(z) = z − log(1 + e^z)` and `log(1 − σ(z)) = −log(1 + e^z)`:

```
ℓ(z, y) = log(1 + e^z) − y·z
```

`np.logaddexp(0, z)` computes `log(1 + e^z)` without overflow. This version needs no clipping and stays exact for huge |z|: for y = 1 and z = −1000 it returns 1000, where the clipped version caps at 27.6. PyTorch's `BCEWithLogitsLoss` and `CrossEntropyLoss` take logits for this reason; `BCELoss` on sigmoid outputs is the less stable choice.

The same trick for softmax: subtract the row max before exponentiating, `z - z.max(axis=1, keepdims=True)`. It doesn't change the result and keeps every exponent ≤ 0. `scipy.special.logsumexp` and `torch.logsumexp` do this for you.

### Gotcha: `np.where` evaluates both branches
```python
np.where(z >= 0, 1 / (1 + np.exp(-z)), np.exp(z) / (1 + np.exp(z)))
```
looks stable but computes **both** expressions on **all** of z, so it still overflows and warns (the test runs under `np.errstate(over="raise")`). Mask first, as the exercise hints, or compute `e = np.exp(-np.abs(z))` once and build both branches from it.

**Drill:** add `log_loss_from_logits(y, z)` using `np.logaddexp`. Test that it matches `m.log_loss(y, m.sigmoid(z))` for `z = X @ w + b` from a fitted model, and that for `y = np.array([1])`, `z = np.array([-1000.0])` it returns 1000 while `m.log_loss` returns about 27.6. Also test `m.sigmoid` against `scipy.special.expit` on `np.linspace(-800, 800, 1001)` inside `np.errstate(over="raise", invalid="raise")`.

---

## 5. The decision threshold

### Thresholds from costs
Suppose a false positive costs `C_FP` and a false negative costs `C_FN`, and p is a **calibrated** probability. Flagging a case costs `(1 − p)·C_FP` in expectation; not flagging costs `p·C_FN`. Flag when the first is smaller:

```
flag if  p > C_FP / (C_FP + C_FN)
```

With the lesson's €5 false alarm and €500 missed fraud, the threshold is 5/505 ≈ 0.01, not 0.5. The default 0.5 is only right when both mistakes cost the same.

### Three ways to choose

| Approach | When | Example |
|---|---|---|
| Cost-based formula | costs known, probabilities calibrated | 5 / 505 |
| Constraint | a policy target | "recall ≥ 95%", as in `threshold_for_recall` |
| Sweep on validation data | costs known, calibration doubtful | minimize total cost over a grid of thresholds |

scikit-learn 1.5 added `TunedThresholdClassifierCV` (sweep with CV for a chosen metric) and `FixedThresholdClassifier`.

### Calibration
"p = 0.3" should mean that about 30% of such cases are positive. Check it with a **reliability curve**: bin the predictions, and plot each bin's mean p against its observed positive rate (`sklearn.calibration.calibration_curve`). Plain logistic regression is usually well calibrated. Class weights, resampling (lesson 003) and many other models (trees, SVMs, boosted ensembles) break calibration. `CalibratedClassifierCV` fixes it with a sigmoid (Platt) or isotonic mapping fitted on held-out data. If you use the cost formula, calibrate first.

### Gotchas
- **Choose on validation, report on test.** A threshold tuned on the test set inflates the test score, like any other tuning.
- **Prevalence shifts move the best threshold.** If fraud doubles next month, calibrated probabilities from the old model are now too low. Monitoring (lesson 012) catches this.
- **Floating-point in `ceil`.** `threshold_for_recall` computes `ceil(target_recall * n_pos)`. `0.07 * 100` is `7.000000000000001` in float64, so `ceil` gives 8, one more positive than needed. It still meets the target, but the threshold is not quite the highest. Rounding first (`np.ceil(round(target_recall * n_pos, 9))`) avoids it.
- **Ties.** If several rows share the threshold probability, `>=` flags all of them, so the real recall can be above the target.

**Drill:** add `threshold_for_cost(cost_fp, cost_fn)` and `total_cost(y, pred, cost_fp, cost_fn)`. On the `data` fixture with a fitted model, `cost_fp=1` and `cost_fn=10`, assert that the formula's threshold gives a lower `total_cost` than 0.5, and comes within 5% of the best threshold found by sweeping `np.linspace(0.01, 0.99, 99)`.

---

## Further reading
- [scikit-learn: Logistic regression](https://scikit-learn.org/stable/modules/linear_model.html#logistic-regression)
- [scikit-learn: Tuning the decision threshold](https://scikit-learn.org/stable/modules/classification_threshold.html)
- [scikit-learn: Probability calibration](https://scikit-learn.org/stable/modules/calibration.html)
- [SciPy: `scipy.special.expit`](https://docs.scipy.org/doc/scipy/reference/generated/scipy.special.expit.html)
- [PyTorch: `torch.nn.BCEWithLogitsLoss`](https://pytorch.org/docs/stable/generated/torch.nn.BCEWithLogitsLoss.html)
- [Google ML crash course: Logistic regression](https://developers.google.com/machine-learning/crash-course/logistic-regression)

Back to [the lesson](README.md).
