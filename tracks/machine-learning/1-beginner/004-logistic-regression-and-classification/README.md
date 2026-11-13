# 004 · Logistic regression and classification

> Track: `machine-learning` · Level: beginner · Time: ~25 min

## Why it matters (2 min)
Most production ML is still "will this user churn / is this transaction fraud / is this ticket urgent?", and logistic regression is the honest baseline every fancier model must beat. It's also the last layer of almost every neural classifier, including an LLM picking its next token. The judgment part is the **threshold**: the model gives a probability, and turning that into a yes/no is a business decision about which mistakes are cheaper, not a default of 0.5.

## Core concepts (8–10 min)

**From a score to a probability.** Same linear score as lesson 002, squashed into (0, 1):

```
z = X @ w + b              # any real number ("log-odds")
p = sigmoid(z) = 1 / (1 + e^-z)
```

**Log loss (binary cross-entropy).** MSE is a poor fit for probabilities. Log loss punishes *confident* mistakes hard:

```
loss = -mean( y·log(p) + (1−y)·log(1−p) )
```

| true y | predicted p | loss |
|---|---|---|
| 1 | 0.9 | 0.11 |
| 1 | 0.5 | 0.69 |
| 1 | 0.01 | 4.6 |

**Gradient.** The calculus works out beautifully: `dw = Xᵀ(p − y) / n`. Same shape as linear regression, so the training loop from lesson 002 barely changes.

**Numerical stability.** `np.exp(1000)` overflows to `inf`. Real implementations rearrange formulas so this never happens (`sigmoid` here; `log_softmax` and `BCEWithLogitsLoss` in PyTorch later). When you see `nan` in a loss, think overflow first.

**The decision threshold.** `predict = p >= threshold`. Lowering the threshold flags more cases: recall goes up, precision goes down. Pick it from the costs: if a missed fraud costs €500 and a false alarm costs €5 of analyst time, 0.5 is almost certainly wrong. Choose the threshold on validation data, never on the test set.

## Hands-on (10–15 min)
Implement `exercise/logreg.py`:

1. `sigmoid` (stable), `predict_proba`, `log_loss`.
2. `gradients` and `fit` (gradient-checked, then compared against scikit-learn's `LogisticRegression`).
3. `predict` with a threshold, and `threshold_for_recall`: the highest threshold that still catches 95% of positives.

```bash
cd tracks/machine-learning
uv run pytest 1-beginner/004-logistic-regression-and-classification
```

## Check yourself
1. Your training loss prints `nan` after a few epochs. Name two likely causes.
2. A model outputs p = 0.3 for a transaction. Is it fraud?
3. Why is logistic regression called "linear" when the sigmoid is curved?

<details>
<summary>Answers</summary>

1. Overflow in `exp` (an unstable sigmoid) or `log(0)` from an unclipped probability; a too-large learning rate that diverges is the other classic.
2. It depends on the threshold, and the threshold depends on the cost of each kind of mistake. The model gives a probability; the business decides what to do with it. (Also: is p even calibrated? A model's "0.3" doesn't always mean 30%.)
3. The decision boundary `X @ w + b = 0` is a straight line (a hyperplane). The sigmoid only rescales the distance from that line into a probability. That's why it can't separate data shaped like two interleaved moons (lesson 007).

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (the sigmoid and log-odds, log loss, the gradient, numerical stability, the decision threshold), each with a drill
- [Google ML crash course: logistic regression](https://developers.google.com/machine-learning/crash-course/logistic-regression)
- [scikit-learn: tuning the decision threshold](https://scikit-learn.org/stable/modules/classification_threshold.html)

## Next
→ [005 · scikit-learn models](../../2-intermediate/005-scikit-learn-models/)
