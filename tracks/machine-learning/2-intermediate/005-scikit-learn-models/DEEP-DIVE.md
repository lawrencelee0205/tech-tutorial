# 005 · Deep dive: scikit-learn models

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/models.py` (or a new test in `test_lesson.py`, using the `m` and `pure_noise` fixtures) that you can check with `uv run pytest 2-intermediate/005-scikit-learn-models`.

Contents:
1. [The estimator API](#1-the-estimator-api)
2. [Pipelines](#2-pipelines)
3. [Leakage](#3-leakage)
4. [Comparing models properly](#4-comparing-models-properly)
5. [Choosing a model](#5-choosing-a-model)

---

## 1. The estimator API

### The contract
Every scikit-learn object follows the same few rules:

| Rule | Example | Why |
|---|---|---|
| Constructor only stores hyperparameters | `LogisticRegression(C=0.1)` | no data is seen until `fit` |
| `fit(X, y)` learns and returns `self` | `model = LogisticRegression().fit(X, y)` | allows chaining |
| Learned state ends in `_` | `coef_`, `scaler.mean_`, `classes_` | tells you what came from data |
| Predictors add `predict`, often `predict_proba` / `decision_function` | | |
| Transformers add `transform` and `fit_transform` | `StandardScaler`, `SelectKBest` | |
| `score(X, y)` has a default metric | accuracy for classifiers, R² for regressors | handy, but rarely the metric you want |

`X` is always 2-D `(n_samples, n_features)`, even for a single feature (`x.reshape(-1, 1)`). `y` is 1-D.

### Parameters are introspectable
`get_params()` returns the constructor arguments as a dict, and `set_params(C=10)` changes them. That's how `GridSearchCV` and `clone` work without knowing anything about your model.

`sklearn.base.clone(est)` builds a **new, unfitted** estimator with the same hyperparameters. `cross_val_score` clones your estimator for every fold, so a fitted model you pass in is never modified, and no state carries over from one fold to the next.

### Writing your own
Inherit from `BaseEstimator` (gives `get_params`/`set_params`) and `TransformerMixin` (gives `fit_transform`):

```python
from sklearn.base import BaseEstimator, TransformerMixin

class ClipOutliers(BaseEstimator, TransformerMixin):
    def __init__(self, z=3.0):
        self.z = z                       # store exactly the argument, nothing else

    def fit(self, X, y=None):
        self.mean_ = X.mean(axis=0)
        self.std_ = X.std(axis=0)
        return self

    def transform(self, X):
        lo, hi = self.mean_ - self.z * self.std_, self.mean_ + self.z * self.std_
        return np.clip(X, lo, hi)
```

Two conventions matter. Don't validate or transform arguments in `__init__` (`clone` and `set_params` bypass that code). And never learn anything in `transform`; it must use only what `fit` stored, or it leaks.

### Gotcha: `fit_transform` on test data
`scaler.fit_transform(X_test)` re-fits on the test rows. It is the single most common leakage bug in notebooks. On test or production data you only ever call `transform`.

**Drill:** add `ClipOutliers` to `exercise/models.py`. Test that `clone(ClipOutliers(z=2.0))` has `z == 2.0` and no `mean_` attribute, that `sklearn.utils.validation.check_is_fitted` raises `NotFittedError` before `fit`, and that `make_pipeline(ClipOutliers(), LogisticRegression())` runs inside `cross_val_score` on `make_moons` data.

---

## 2. Pipelines

### Names and nested parameters
`make_pipeline` names each step after its class, lowercased: `standardscaler`, `logisticregression`. `Pipeline([("scale", StandardScaler()), ("clf", LogisticRegression())])` lets you choose names. Parameters of a step are addressed as `<step>__<param>`, with a double underscore:

```python
pipe = make_pipeline(StandardScaler(), LogisticRegression())
pipe.named_steps["logisticregression"]     # the step itself
pipe.set_params(logisticregression__C=0.1)
pipe[:-1].transform(X)                       # slicing: everything but the model
```

### Tuning the whole pipeline
Because a pipeline is an estimator, `GridSearchCV` can tune any step, preprocessing included:

```python
from sklearn.model_selection import GridSearchCV

grid = GridSearchCV(
    make_pipeline(SelectKBest(f_classif), LogisticRegression()),
    {"selectkbest__k": [5, 10, 20], "logisticregression__C": [0.01, 0.1, 1, 10]},
    cv=StratifiedKFold(5, shuffle=True, random_state=0),
    scoring="roc_auc",
)
grid.fit(X_train, y_train)
grid.best_params_, grid.best_score_
grid.best_estimator_      # refitted on all of X_train (refit=True is the default)
```

Every candidate is fitted inside each fold, so selection and scaling never see the fold's test rows.

### Different columns, different steps
Real tables mix numbers, categories and text. `ColumnTransformer` applies a different pipeline to each group of columns and concatenates the results. Lesson 006 builds the same thing by hand in its `Preprocessor`.

### Useful options

| Option | What it does |
|---|---|
| `Pipeline(..., memory="cache_dir")` | caches fitted transformers, so a grid search over the model's params doesn't refit expensive preprocessing |
| `pipe.set_output(transform="pandas")` (1.2+) | transformers return DataFrames with column names |
| `pipe.get_feature_names_out()` | names of the columns reaching the model (when every step supports it) |
| `"passthrough"` as a step | skip a step, handy as a grid option |

### Ship the pipeline, not the model
Save the whole fitted pipeline (`joblib.dump(pipe, path)`). Shipping the model alone means re-implementing the preprocessing in the serving code, and any small mismatch (a different mean, a column order) silently corrupts predictions. Lesson 011 deals with deployment.

**Drill:** add `tune_pipeline(X, y, seed=0)` that grid-searches `build_pipeline(LogisticRegression())` over `{"logisticregression__C": [0.01, 0.1, 1, 10]}` with ROC-AUC and a shuffled `StratifiedKFold`. Test on `make_moons(n_samples=400, noise=0.25, random_state=0)` that `best_params_["logisticregression__C"]` is one of the four values, that `best_estimator_.steps[0][1].mean_` equals `X.mean(axis=0)` (the refit saw all rows), and that `best_score_ > 0.85`.

---

## 3. Leakage

### Why selection on noise looks so good
With 2000 random features and 100 rows, each feature's sample correlation with random labels is roughly normal with standard deviation 1/√100 = 0.1. The largest of 2000 such values is around 0.35. `SelectKBest` keeps the 20 luckiest columns, whose chance correlation holds for **every** row, test folds included, because it was computed on all of them. Cross-validation then measures how well a model exploits a coincidence it has already been shown.

The effect grows with the number of candidates. On the lesson's `pure_noise` data (5-fold, k = 20), leaky accuracy is about 0.63 when choosing from 50 columns and about 0.8 from 2000, while the honest pipeline stays near 0.5.

### The common forms

| Leak | How it happens | Fix |
|---|---|---|
| Preprocessing on all rows | scaler, imputer, PCA fitted before CV | put it in the pipeline |
| Feature selection on all rows | the lesson's example | put it in the pipeline |
| Resampling before CV | SMOTE copies of a test row land in training | resample inside the training fold only (`imblearn.pipeline.Pipeline`) |
| Target encoding | category means computed with test labels | `TargetEncoder` (1.3+), which cross-fits internally |
| Target leakage | a feature known only after the outcome | remove it (lesson 006) |
| Group or time leakage | same user, or the future, on both sides | `GroupKFold`, `TimeSeriesSplit` (lesson 003) |
| Tuning on the test set | choosing anything by test score | validation folds or nested CV (section 4) |

### How bad is it?
Leaks that use only `X` (scaling, PCA, imputation) usually inflate scores a little: a mean computed on 100% instead of 80% of rows barely changes. Leaks that use `y` (selection, target encoding, resampling, tuning) can invent a model from nothing, as the tests show. Both are bugs; the second kind is the dangerous one.

### Smell tests
- A score far above what anyone has reported on similar data.
- A large drop between CV and a later, truly held-out set.
- Accuracy on shuffled labels well above chance: run the pipeline on `rng.permutation(y)`; an honest setup scores about chance.

The last one is built into scikit-learn as `sklearn.model_selection.permutation_test_score`.

**Drill:** add a test that runs `m.leaky_cv_accuracy` and `m.honest_cv_accuracy` on `X[:, :50]` and on the full `X` from `pure_noise`. Assert the leaky score is higher with 2000 candidates than with 50, and the honest score stays inside `(0.3, 0.7)` for both. Then write `leaky_scaling_cv_accuracy` that fits `StandardScaler` on all rows before CV (with all features, no selection) and confirm it is also near 0.5: an `X`-only leak can't invent signal here.

---

## 4. Comparing models properly

### Same folds, paired differences
Passing one splitter object with a fixed `random_state` to every `cross_val_score` call gives every model identical folds. Then the right comparison is **per fold**: compute `score_A[i] − score_B[i]` for each fold i and look at those differences. Fold difficulty affects both models alike, so the differences are less noisy than the two separate means suggest.

On the lesson's moons data, a forest beats logistic regression on mean ROC-AUC, yet loses on one of the five folds. A consistent sign across folds (and across repeated CV seeds) is stronger evidence than a gap in the means.

### More than one number
`cross_validate` returns several metrics and timings at once:

```python
from sklearn.model_selection import cross_validate

res = cross_validate(pipe, X, y, cv=cv,
                     scoring=["roc_auc", "average_precision"],
                     return_train_score=True)
res["test_roc_auc"], res["train_roc_auc"], res["fit_time"]
```

A large gap between train and test scores means overfitting (lesson 008). Fit time matters too: a model 0.002 better but 50× slower to train is rarely worth it.

### Baselines

| `DummyClassifier(strategy=...)` | Predicts | ROC-AUC |
|---|---|---|
| `"prior"` (the default) | class frequencies as probabilities, majority class as label | 0.5 |
| `"most_frequent"` | majority class | 0.5 |
| `"stratified"` | random labels with the training class ratio | about 0.5 |
| `"uniform"` | random labels, equal odds | about 0.5 |

`DummyRegressor(strategy="mean")` is the regression version (R² = 0 on training data). Also compare against a **simple real model**: if gradient boosting barely beats logistic regression, ship logistic regression.

### Nested CV
Tuning picks the configuration with the best CV score, and the best of many noisy scores is biased upwards. To measure the **tuning procedure** honestly, put the search inside an outer CV:

```python
inner = StratifiedKFold(5, shuffle=True, random_state=0)
outer = StratifiedKFold(5, shuffle=True, random_state=1)
grid = GridSearchCV(pipe, param_grid, cv=inner)
cross_val_score(grid, X, y, cv=outer)    # each outer fold runs its own grid search
```

On the `pure_noise` data, a grid over `selectkbest__k` and `logisticregression__C` reports a `best_score_` around 0.6, while the nested estimate is near 0.5. The difference is pure selection bias.

**Drill:** add `fold_scores(models, X, y, k=5, seed=0)` that returns `{name: np.ndarray of k ROC-AUC scores}` on one shared splitter (reuse `build_pipeline`). Test on moons that `fold_scores(...)["forest"].mean()` matches `m.compare_models(...)["forest"][0]`, and print the per-fold differences forest − logreg. Then add a nested-CV test on `pure_noise` that asserts the nested mean accuracy is inside `(0.3, 0.7)` and prints `grid.best_score_` next to it.

---

## 5. Choosing a model

### A practical comparison

| | Logistic regression | Random forest | Hist gradient boosting | k-NN |
|---|---|---|---|---|
| Needs scaling | yes (for speed and regularization) | no | no | **yes**, distances |
| Missing values | no, impute first | supported in recent versions | yes, natively | no |
| Captures interactions | only if you add them | yes | yes | yes |
| Probabilities | usually well calibrated | often under-confident near 0 and 1 | reasonable, check | coarse (k neighbours) |
| Training cost | low | moderate, parallel | low to moderate, fast on large n | none, but slow predictions |
| Interpretability | coefficients | feature importances | feature importances | examples |
| Key hyperparameters | `C` | `n_estimators`, `max_features`, `min_samples_leaf` | `learning_rate`, `max_iter`, `max_leaf_nodes` | `n_neighbors`, `weights` |

Tree models split on thresholds, so monotonic transforms (scaling, logs) don't change them. That's why the scaler in `build_pipeline` is harmless but useless for the forest.

### Rules of thumb
- Start with a dummy baseline and logistic regression. They take seconds and set the bar.
- On tabular data, gradient boosted trees (`HistGradientBoostingClassifier`, or XGBoost/LightGBM) are usually the strongest single model. `HistGradientBoosting` bins features into at most 255 bins, which makes it fast on large n.
- k-NN suffers in high dimensions: as d grows, all pairwise distances become similar. It's rarely the final choice, but it's a good sanity check with meaningful features or embeddings.
- Neural networks (lesson 007) shine on images, audio and text. On ordinary tables they rarely beat boosted trees without significant tuning.

### Gotcha: unscaled k-NN
Multiply one moons feature by 1000 and k-NN without a scaler sees only that feature. On that data, 5-fold ROC-AUC is about 0.88 without scaling and about 0.96 with `build_pipeline`. Trees don't care.

**Drill:** add a test with `X, y = make_moons(n_samples=400, noise=0.25, random_state=0)` and `X = X * [1, 1000]`. Using one shared `StratifiedKFold`, assert that `build_pipeline(KNeighborsClassifier())` beats a bare `KNeighborsClassifier()` on ROC-AUC, and that `HistGradientBoostingClassifier(random_state=0)` without a scaler scores above 0.9. Then add it to the dict you pass to `m.compare_models` and check it beats `"baseline"`.

---

## Further reading
- [scikit-learn: Developing scikit-learn estimators (API conventions)](https://scikit-learn.org/stable/developers/develop.html)
- [scikit-learn: Pipelines and composite estimators](https://scikit-learn.org/stable/modules/compose.html)
- [scikit-learn: Cross-validation](https://scikit-learn.org/stable/modules/cross_validation.html)
- [scikit-learn: Tuning the hyper-parameters of an estimator](https://scikit-learn.org/stable/modules/grid_search.html)
- [scikit-learn: Common pitfalls and recommended practices](https://scikit-learn.org/stable/common_pitfalls.html)
- [scikit-learn: Nested versus non-nested cross-validation (example)](https://scikit-learn.org/stable/auto_examples/model_selection/plot_nested_cross_validation_iris.html)

Back to [the lesson](README.md).
