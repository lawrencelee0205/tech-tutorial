# 006 · Feature engineering

> Track: `machine-learning` · Level: intermediate · Time: ~30 min

## Why it matters (2 min)
Real data is a table with gaps, strings, free text and columns nobody fully understands. On tabular problems, what you feed the model usually matters more than which model you pick. The judgment calls (what does a missing value *mean*? Will this category exist next month? Is this column only known *after* the outcome?) depend on knowing the business, which is exactly what a code generator doesn't have.

## Core concepts (8–10 min)

**Fit on train, transform everything.** Every step learns something (a median, a category list, a vocabulary). Learn it from training rows only, store it, and apply the *same* stored values to validation, test and production traffic. This is lesson 005's leakage rule, now applied to your own code.

| Raw column | Problem | Standard fix |
|---|---|---|
| Numbers on different scales | slow training, distance dominated by big columns | standardize (z-score) |
| Missing values | most models crash on NaN | impute (median) **+ a "was missing" indicator** |
| Categories (`"pro"`, `"basic"`) | models need numbers; `pro=2` invents an order | one-hot encode; unseen category → all zeros |
| Free text | variable length | bag of words / TF-IDF (or embeddings, lesson 009) |
| Timestamps | raw epoch seconds mean nothing | hour, weekday, "days since signup" |

**Missingness is information.** If churners skip the optional "monthly budget" field more often, the *fact* it's missing predicts churn. Imputing silently throws that away; the indicator keeps it.

**Unseen values in production.** Training saw `basic/pro/enterprise`; next month marketing launches `trial`. Your encoder must not crash, and someone should be alerted (lesson 012).

**Target leakage: the feature that's too good.** A column only known *after* the outcome (`refund_issued` when predicting churn, `discharge_code` when predicting admission) gives a near-perfect offline score and is useless at prediction time. Red flag: one feature alone almost perfectly separates the classes. Real problems are rarely that easy.

```python
for each column:  auc = roc_auc(y, column)
    if max(auc, 1 - auc) > 0.95:  investigate before celebrating
```

## Hands-on (10–15 min)
Implement the functions in `exercise/features.py`. `Preprocessor` (already written) glues them together the way scikit-learn's `ColumnTransformer` would.

1. `fit_median_imputer` / `impute` (with indicator columns).
2. `fit_categories` / `one_hot_encode` (unknown → zeros).
3. `tokenize`, `build_vocabulary`, `bag_of_words`.
4. `suspicious_features`: a leakage smoke detector.

```bash
cd tracks/machine-learning
uv run pytest 2-intermediate/006-feature-engineering
```

## Check yourself
1. Why fill missing values with the *training* median instead of the median of whatever batch you're predicting?
2. You encode `city` as integers 0..499 and feed it to a logistic regression. What goes wrong?
3. A loan-default model has 0.99 AUC. The top feature is `collections_contact_count`. What do you ask?

<details>
<summary>Answers</summary>

1. The model was trained on data imputed with the training median. Production must transform inputs identically. Also a single-row request has no meaningful median, and a batch median would make a row's prediction depend on the other rows in its batch.
2. It treats city 499 as "more" than city 3 and fits one slope across arbitrary IDs. Use one-hot (or, for many categories, target/frequency encoding fitted inside CV, or embeddings).
3. "When is this value known?" Collection calls happen *after* someone stops paying, so it leaks the label. Rebuild features as of the prediction moment.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (fit on train and transform everything, missing values, categories and unseen values, text features, timestamps, target leakage), each with a drill
- [scikit-learn: preprocessing data](https://scikit-learn.org/stable/modules/preprocessing.html)
- [scikit-learn: ColumnTransformer for heterogeneous data](https://scikit-learn.org/stable/modules/compose.html#columntransformer-for-heterogeneous-data)
- [Kaggle: data leakage](https://www.kaggle.com/code/alexisbcook/data-leakage)

## Next
→ [007 · Neural networks in PyTorch](../007-neural-networks-in-pytorch/)
