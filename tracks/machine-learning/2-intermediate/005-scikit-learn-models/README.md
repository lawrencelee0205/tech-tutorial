# 005 · scikit-learn models

> Track: `machine-learning` · Level: intermediate · Time: ~25 min

## Why it matters (2 min)
You've built the pieces by hand; in practice you'll use scikit-learn, where trying a new model is one line. That makes the hard part *comparing* models honestly: same folds, a dumb baseline, and no information from the test rows sneaking into training. Leakage produces models that look brilliant in the notebook and fail in production, and an AI assistant will write the leaky version just as confidently as the correct one.

## Core concepts (8–10 min)

**One API for everything.** Every estimator has `fit(X, y)`; models add `predict` / `predict_proba`; transformers (scalers, encoders, selectors) add `transform`. Learned state ends in `_` (`scaler.mean_`, `model.coef_`).

**Pipelines.** Chain transformers and a model into one estimator:

```python
pipe = make_pipeline(StandardScaler(), LogisticRegression())
pipe.fit(X_train, y_train)     # scaler learns train mean/std, model trains on scaled data
pipe.predict(X_test)           # scaler *applies* the train mean/std, then predicts
```

A pipeline isn't just tidy: when you cross-validate it, **every preprocessing step is re-fitted on each training fold**. That's what prevents leakage.

**Leakage, the classic version.** You have 2000 features and 100 rows. You pick the 20 features most correlated with the label (using all rows), then cross-validate. On *pure random noise* this reports ~85% accuracy. Selection already peeked at the test folds' labels, so CV only confirms what selection memorised. Rule: **anything that looks at data is part of the model** and must sit inside the CV loop.

**Comparing models properly.**
- Same CV folds for every model (fix `random_state` once, reuse the splitter).
- Always include a baseline (`DummyClassifier`). If you can't beat it clearly, you have nothing.
- Look at mean **and** std. A 0.01 gap with 0.03 std is noise.
- Keep a final test set aside; touch it once, for the model you've already chosen.

| Model | Good default when |
|---|---|
| `LogisticRegression` | baseline, interpretable, linear signal |
| `RandomForestClassifier` / `HistGradientBoostingClassifier` | tabular data with interactions; usually the strongest choice on tables |
| `KNeighborsClassifier` | small data, meaningful distances (needs scaling) |

## Hands-on (10–15 min)
Implement `exercise/models.py`:

1. `build_pipeline`: scaler + model.
2. `compare_models`: CV-score several models plus a dummy baseline, on identical folds.
3. `leaky_cv_accuracy` (on purpose!) and `honest_cv_accuracy`. The tests run both on pure noise.

```bash
cd tracks/machine-learning
uv run pytest 2-intermediate/005-scikit-learn-models
```

## Check yourself
1. Why does `compare_models` create the `StratifiedKFold` once instead of passing `cv=5` with a fresh shuffle per model?
2. A teammate scales the full dataset with `StandardScaler`, then runs `cross_val_score`. Is that leakage? How bad?
3. Your model beats the baseline by 0.02 ROC-AUC, with fold std 0.04. What do you tell your manager?

<details>
<summary>Answers</summary>

1. So every model is scored on exactly the same splits. Otherwise part of the difference between models is just luck of the split, and you can't tell which.
2. Yes, technically: test-fold means and stds influenced the training data. With scaling it's usually mild (a few rows barely move a mean), but the same pattern with feature selection, target encoding or oversampling is severe. Build the habit: put it in the pipeline.
3. That the difference is within noise; we have no evidence the model helps. Next steps: more data, better features, repeated CV, or accept that the signal may not be there.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (the estimator API, pipelines, leakage, comparing models, choosing a model), each with a drill
- [scikit-learn: common pitfalls (leakage)](https://scikit-learn.org/stable/common_pitfalls.html)
- [Choosing the right estimator](https://scikit-learn.org/stable/machine_learning_map.html)

## Next
→ [006 · Feature engineering](../006-feature-engineering/)
