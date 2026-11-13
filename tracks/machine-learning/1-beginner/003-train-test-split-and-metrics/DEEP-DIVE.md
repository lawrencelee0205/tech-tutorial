# 003 · Deep dive: Train/test split and metrics

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/metrics.py` (or a new test in `test_lesson.py`) that you can check with `uv run pytest 1-beginner/003-train-test-split-and-metrics`.

Contents:
1. [Holding data out](#1-holding-data-out)
2. [The confusion matrix](#2-the-confusion-matrix)
3. [Precision, recall and F-scores](#3-precision-recall-and-f-scores)
4. [ROC-AUC](#4-roc-auc)
5. [Imbalanced data and baselines](#5-imbalanced-data-and-baselines)
6. [Cross-validation](#6-cross-validation)

---

## 1. Holding data out

### Three sets, three jobs

| Set | Used for | Touched |
|---|---|---|
| Train | fitting weights | every epoch |
| Validation (or CV folds) | choosing models, features, thresholds, hyperparameters | many times |
| Test | one final, unbiased estimate | **once**, at the end |

Every decision you make by looking at a score leaks a little information from that data into the model. Do it hundreds of times on the test set and you've fitted the test set. The validation set absorbs that bias so the test set doesn't have to.

### A random split is only correct if rows are independent
A random split assumes tomorrow's data looks like a random sample of today's. Often it doesn't:

| Data | Problem with a random split | Split instead by |
|---|---|---|
| Time series, anything with a timestamp | trains on the future, tests on the past | time: train before a cutoff date, test after |
| Several rows per user/patient/device | the same person lands in train and test, so the model can recognise them | group: all rows of one person go to one side |
| Near-duplicates (images, scraped text) | the "unseen" test item was effectively in training | deduplicate first, then split |

The question to ask: "at prediction time, what will the model **not** have seen?" Make the test set match that.

### How big should the test set be?
The standard error of an accuracy estimate p on n test rows is about √(p(1−p)/n). With n = 1,000 and p = 0.9, that's about 0.009, so a 95% interval is roughly ±0.02. Two models 0.01 apart on that test set are not distinguishable. For rare positives, what matters is the number of **positives** in the test set, not the total.

### Gotcha: preprocessing before splitting
Lesson 001's answer: standardizing (or imputing, or selecting features) on all rows before the split leaks test statistics into training. Split first, then fit every data-dependent step on train only. Lesson 005 automates this with pipelines.

**Drill:** add `group_train_test_split(groups, test_ratio, seed=0)` to `exercise/metrics.py` that shuffles the **unique** group IDs and puts whole groups into the test set until it holds about `test_ratio` of the rows. Return `(train_idx, test_idx)`. Test it with `groups = np.repeat(np.arange(50), 4)`: no group may appear on both sides, and every index appears exactly once.

---

## 2. The confusion matrix

### Layout
The exercise and scikit-learn both use rows = actual, columns = predicted, ordered `[0, 1]`:

```
            pred 0   pred 1
actual 0  [[  TN  ,   FP  ],
actual 1   [  FN  ,   TP  ]]
```

Other tools put "predicted" on the rows or the positive class first. Always check which convention a table uses before reading it.

### Everything comes from four numbers
With P = TP + FN actual positives and N = TN + FP actual negatives:

| Name | Formula | Also called |
|---|---|---|
| Recall | TP / P | sensitivity, true positive rate (TPR) |
| Specificity | TN / N | true negative rate |
| False positive rate (FPR) | FP / N | 1 − specificity |
| Precision | TP / (TP + FP) | positive predictive value |
| Negative predictive value | TN / (TN + FN) | |
| Accuracy | (TP + TN) / (P + N) | |

Recall and specificity are conditioned on the **actual** class, so they don't change when the class balance changes. Precision is conditioned on the **prediction**, so it depends heavily on how common positives are. A test with 99% recall and 99% specificity has a precision of only about 50% when 1% of cases are positive.

### Multi-class
For k classes the matrix is k × k. `np.bincount(y_true * k + y_pred, minlength=k*k).reshape(k, k)` builds it in one vectorized line. Per-class precision and recall come from treating each class as "positive" against the rest, then averaging:
- **macro**: average of per-class scores (every class counts equally),
- **micro**: pool all TP/FP/FN first (dominated by frequent classes),
- **weighted**: macro weighted by class frequency.

**Drill:** generalize `confusion_matrix` to `confusion_matrix_k(y_true, y_pred, k)` using the `bincount` trick. Test it against `sklearn.metrics.confusion_matrix(y_true, y_pred, labels=range(k))` on `rng.integers(0, 4, 200)`, and check that for `k=2` it equals your original `confusion_matrix`.

---

## 3. Precision, recall and F-scores

### F1 is a harmonic mean
```
F1 = 2PR / (P + R) = 2TP / (2TP + FP + FN)
```

The harmonic mean is dominated by the smaller value. P = 1.0 with R = 0.1 gives F1 ≈ 0.18, while the arithmetic mean would say 0.55. That's the point: F1 is only high when both are. The second form shows F1 ignores TN entirely, which is also why it is popular for rare-positive problems.

### F-beta: say how much more recall matters
```
F_β = (1 + β²) · P · R / (β² · P + R)
```

β > 1 weights recall more, β < 1 weights precision more. F2 is common in screening; F0.5 in spam filtering. `sklearn.metrics.fbeta_score` implements it.

### 0/0 cases
If the model predicts no positives, precision is 0/0. The exercise defines it as 0.0. scikit-learn warns and uses 0.0 by default; the `zero_division` argument controls this. Whatever you choose, report it, because averaging over folds with many 0/0 folds can hide that a model never fires.

### Precision and recall move with the threshold
These metrics are for hard predictions. Change the threshold (lesson 004) and both change: lowering it usually raises recall and lowers precision. Comparing two models at their default thresholds can compare the thresholds more than the models. Either fix a target (say recall ≥ 0.9) and compare precision there, or use a threshold-free metric (section 4).

### Gotcha: averaging across folds vs pooling
The mean of five per-fold F1 scores is not the F1 of the pooled predictions, because F1 isn't linear in the counts. Both are legitimate; just don't compare one with the other.

**Drill:** add `fbeta(y_true, y_pred, beta)` built on your `confusion_matrix`. Test it against `sklearn.metrics.fbeta_score` for `beta` in `[0.5, 1, 2]`, and check that `fbeta(..., 1)` equals the F1 from `precision_recall_f1`.

---

## 4. ROC-AUC

### Two equivalent definitions
1. **The curve.** Sweep the threshold from +∞ down to −∞. At each threshold, plot TPR (recall) against FPR. AUC is the area under that curve.
2. **The ranking probability.** AUC = P(score of a random positive > score of a random negative), with ties counting ½. That's what the exercise computes.

The two are equal. The second is the more useful intuition: AUC measures **ranking**, so any strictly increasing transform of the scores (multiply by 10, take the log, apply a sigmoid) leaves it unchanged.

### An O(n log n) version
The exercise compares every positive with every negative, which needs `len(pos) × len(neg)` memory. With 100,000 of each that's 10¹⁰ comparisons. The rank formula (the Mann–Whitney U statistic) needs only a sort:

```
r     = ranks of all scores (1 = lowest), ties get the average rank
AUC   = (Σ r over positives − n_pos(n_pos + 1)/2) / (n_pos · n_neg)
```

`scipy.stats.rankdata` computes average ranks. scipy is installed alongside scikit-learn.

### What AUC doesn't tell you
- **Nothing about calibration.** Scores 0.51 vs 0.49 and 0.99 vs 0.01 can have the same AUC.
- **Nothing about any particular threshold.** You still have to choose one to make decisions.
- **It can look good on rare positives while precision is poor.** With 1% positives, an FPR of 5% means many more false alarms than true positives. The PR curve (section 5) shows that; the ROC curve hides it.
- **It's undefined with a single class.** A CV fold with zero positives makes `roc_auc_score` raise. Stratified folds prevent that.

**Drill:** add `roc_auc_rank(y_true, scores)` using `scipy.stats.rankdata` and the formula above. Test that it matches `m.roc_auc` on the `test_roc_auc` data, on scores with many ties (`np.round(scores, 1)`), and that `roc_auc_rank(y, 10 * scores + 3)` gives the same value as `roc_auc_rank(y, scores)`.

---

## 5. Imbalanced data and baselines

### Always print the baseline
Before any model, compute what a trivial model gets:

| Metric | "Always predict 0" | Random scores | Perfect |
|---|---|---|---|
| Accuracy | 1 − prevalence | depends on how often it predicts 1 | 1 |
| Recall, precision, F1 | 0 | about prevalence (for P) | 1 |
| ROC-AUC | 0.5 (all scores tie) | 0.5 | 1 |
| PR-AUC / average precision | prevalence | about prevalence | 1 |

The baseline for PR-AUC is the prevalence, not 0.5. A PR-AUC of 0.3 is poor at 25% positives and impressive at 1%.

### PR curves and average precision
The precision–recall curve plots precision against recall as the threshold moves. It ignores true negatives, so it reacts directly to false alarms among a sea of negatives. `sklearn.metrics.average_precision_score` summarises it as

```
AP = Σₙ (Rₙ − Rₙ₋₁) · Pₙ
```

over thresholds n in decreasing score order: precision weighted by the recall gained at each step.

### Handling imbalance

| Technique | Effect | Watch out |
|---|---|---|
| Pick a better metric and threshold | No change to the model | Usually the first and best fix |
| Class weights (`class_weight="balanced"`) | Errors on the rare class cost more | Predicted probabilities are no longer calibrated |
| Undersample negatives | Faster training | Throws data away; also distorts probabilities |
| Oversample positives (e.g. SMOTE from `imbalanced-learn`) | More positive examples | Must happen **inside** CV on training folds only, or it leaks |

Probabilistic models trained on the true class ratio often rank well already. The imbalance mostly bites at the threshold and in the metric, which is why lesson 004 is about the threshold.

**Drill:** add `average_precision(y_true, scores)` to `exercise/metrics.py`: sort by score descending, compute precision and recall at each cut, and apply the AP formula (assume no tied scores). Test it against `sklearn.metrics.average_precision_score` on continuous random scores, and test that random scores on the `imbalanced` fixture give an AP close to `y.mean()` (say within 0.03).

---

## 6. Cross-validation

### What k-fold estimates
Each fold's model is trained on (k−1)/k of the data, so CV estimates the performance of "this recipe trained on slightly less data than you have". The final model, retrained on everything, is usually a bit better. CV is for **comparing recipes and choosing settings**, not for producing the model you ship.

### Choosing k
- k = 5 or 10 is standard.
- Larger k: training sets closer to full size, more compute, and folds that overlap more.
- Leave-one-out (k = n) is rarely worth it outside tiny datasets.
- Repeat CV with different seeds (`RepeatedStratifiedKFold`) to reduce the luck of a single partition.

### The std is an underestimate
Fold scores aren't independent: any two training sets share most of their rows. There is no unbiased estimator of the variance of k-fold CV (Bengio and Grandvalet, 2004). Treat mean ± std as a rough guide to stability, not as a confidence interval.

### Splitter cheat sheet (scikit-learn)

| Splitter | Use when |
|---|---|
| `KFold(shuffle=True)` | regression, balanced classes |
| `StratifiedKFold` | classification, especially imbalanced |
| `GroupKFold` | several rows per entity (user, patient) |
| `StratifiedGroupKFold` (scikit-learn 1.0+) | both of the above |
| `TimeSeriesSplit` | ordered data: each fold trains on the past and tests on the next block |

### Tuning inside CV: nested CV
If you choose hyperparameters by their CV score, that best score is optimistically biased: you picked the luckiest configuration. Nested CV puts the tuning loop (inner CV) inside each outer training fold, and the outer folds only measure. With scikit-learn that's just `cross_val_score(GridSearchCV(...), X, y, cv=outer)`, covered in lesson 005.

### Gotcha: one fold, two roles
Never use a test fold to early-stop, choose a threshold or select features and then report its score. Anything decided from a fold must be decided from that fold's **training** part.

**Drill:** add a test that calls `m.cross_validate` on the `imbalanced` fixture with seeds 0 to 9 and collects the mean F1 for each seed. Print the range. Then assert that every fold returned by `m.stratified_kfold(y, k=5, seed=s)` has at least one positive for all ten seeds, which is the guarantee stratification gives you that plain shuffled k-fold doesn't.

---

## Further reading
- [scikit-learn: Metrics and scoring](https://scikit-learn.org/stable/modules/model_evaluation.html)
- [scikit-learn: Cross-validation](https://scikit-learn.org/stable/modules/cross_validation.html)
- [Google ML crash course: Classification (accuracy, precision, recall, ROC and AUC)](https://developers.google.com/machine-learning/crash-course/classification)
- [Fawcett (2006): An introduction to ROC analysis, Pattern Recognition Letters 27(8)](https://doi.org/10.1016/j.patrec.2005.10.010)
- [Saito and Rehmsmeier (2015): The precision-recall plot is more informative than the ROC plot when evaluating binary classifiers on imbalanced datasets, PLOS ONE](https://doi.org/10.1371/journal.pone.0118432)

Back to [the lesson](README.md).
