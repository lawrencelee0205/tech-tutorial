# 003 · Train/test split and metrics

> Track: `machine-learning` · Level: beginner · Time: ~25 min

## Why it matters (2 min)
A model is only as good as the number you measure it with, and the most common ML failure is a wrong number that looks great: 99% accuracy on a fraud dataset where 1% of rows are fraud, or a score measured on data the model already saw. AI tools will happily generate a training script and report "accuracy: 0.97". Deciding whether that number means anything, and which metric the business actually cares about, is your job.

## Core concepts (8–10 min)

**Hold data out.** Score a model only on rows it never trained on. Training error measures memory; test error estimates how it does on tomorrow's data.

**The confusion matrix** is the source of every classification metric:

|                 | predicted 0 | predicted 1 |
|-----------------|-------------|-------------|
| **actual 0**    | TN          | FP (false alarm) |
| **actual 1**    | FN (missed) | TP          |

| Metric | Formula | Question it answers |
|---|---|---|
| Accuracy | (TP+TN) / all | How often am I right overall? Misleading when classes are imbalanced. |
| Precision | TP / (TP+FP) | When I flag something, how often is it real? (cost of false alarms) |
| Recall | TP / (TP+FN) | Of the real positives, how many did I catch? (cost of misses) |
| F1 | 2PR / (P+R) | One number that is low if *either* P or R is low. |
| ROC-AUC | P(score of random positive > score of random negative) | How well does the model *rank*, independent of any threshold? 0.5 = coin flip. |

**Imbalanced data.** With 5% positives, "always predict 0" gets 95% accuracy and 0 recall. Report precision/recall/F1 (or PR-AUC) for the class you care about, and always compare against that dumb baseline.

**Cross-validation.** One split gives one noisy number. k-fold CV trains k models, each tested on a different 1/k of the data, and reports the mean and spread. **Stratified** folds keep the class ratio in every fold; without it, a fold can end up with almost no positives.

```
fold 1: [TEST][train][train][train][train]
fold 2: [train][TEST][train][train][train]
...      -> 5 scores -> report mean ± std
```

**One more rule:** the final test set is touched *once*, at the end. If you tune against it, it quietly becomes training data.

## Hands-on (10–15 min)
Implement the functions in `exercise/metrics.py` with numpy (the tests compare against scikit-learn):

1. `confusion_matrix`, `accuracy`, `precision_recall_f1`.
2. `roc_auc` via the "compare every positive with every negative" definition.
3. `stratified_kfold` and `cross_validate`.

```bash
cd tracks/machine-learning
uv run pytest 1-beginner/003-train-test-split-and-metrics
```

Bonus: in `test_cross_validate`, print the five fold scores. How big is the spread? That's how much a single split could have lied to you.

## Check yourself
1. A cancer screening model and a spam filter: which should optimise for recall, and which for precision?
2. Model A has accuracy 0.96, model B 0.93, on a dataset with 4% positives. What do you need to know before picking A?
3. CV gives F1 scores of 0.81, 0.62, 0.79, 0.85, 0.60. What does the spread tell you?

<details>
<summary>Answers</summary>

1. Screening: recall (a missed cancer is far worse than a follow-up test). Spam: precision (losing a real email to the spam folder is worse than letting some spam through).
2. A's 0.96 is exactly the "always predict negative" baseline, so it might have learned nothing. Look at recall, precision/F1 or PR-AUC on the positive class.
3. The estimate is unstable: performance depends heavily on which rows land in the test fold (small data, rare positives, or subgroups the model handles badly). Report mean ± std, and don't trust a 0.02 improvement between models.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (holding data out, the confusion matrix, precision/recall/F-scores, ROC-AUC, imbalanced data, cross-validation), each with a drill
- [scikit-learn: model evaluation](https://scikit-learn.org/stable/modules/model_evaluation.html)
- [Google ML crash course: classification metrics](https://developers.google.com/machine-learning/crash-course/classification)

## Next
→ [004 · Logistic regression and classification](../004-logistic-regression-and-classification/)
