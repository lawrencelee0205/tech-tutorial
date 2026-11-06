"""Lesson 005: scikit-learn's fit/predict API, pipelines, honest model comparison, and leakage."""

import numpy as np
from sklearn.dummy import DummyClassifier
from sklearn.feature_selection import SelectKBest, f_classif
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold, cross_val_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler


def build_pipeline(model):
    """StandardScaler followed by `model`, as one estimator with fit/predict.

    Inside cross-validation the scaler is re-fitted on each training fold only, so no test statistics leak.
    """
    return make_pipeline(StandardScaler(), model)


def compare_models(models: dict, X: np.ndarray, y: np.ndarray, k: int = 5, seed: int = 0) -> dict:
    """Cross-validate every model on the *same* folds. Returns {name: (mean_score, std_score)}.

    Wrap each model in build_pipeline, score with "roc_auc", and include a "baseline"
    entry: DummyClassifier(strategy="prior"), the model that learned nothing.
    """
    cv = StratifiedKFold(n_splits=k, shuffle=True, random_state=seed)
    candidates = {"baseline": DummyClassifier(strategy="prior"), **models}
    results = {}
    for name, model in candidates.items():
        scores = cross_val_score(build_pipeline(model), X, y, cv=cv, scoring="roc_auc")
        results[name] = (float(scores.mean()), float(scores.std()))
    return results


def leaky_cv_accuracy(X: np.ndarray, y: np.ndarray, n_features: int = 20, seed: int = 0) -> float:
    """THE WRONG WAY: pick the n_features most label-correlated columns using ALL rows, then cross-validate.

    Mean accuracy over 5 stratified folds of LogisticRegression on the pre-selected columns.
    """
    X_selected = SelectKBest(f_classif, k=n_features).fit_transform(X, y)  # saw every label, incl. test folds
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=seed)
    return float(cross_val_score(LogisticRegression(), X_selected, y, cv=cv).mean())


def honest_cv_accuracy(X: np.ndarray, y: np.ndarray, n_features: int = 20, seed: int = 0) -> float:
    """THE RIGHT WAY: the same steps, but feature selection lives inside the pipeline, so each fold
    selects features using its own training rows only."""
    pipe = make_pipeline(SelectKBest(f_classif, k=n_features), LogisticRegression())
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=seed)
    return float(cross_val_score(pipe, X, y, cv=cv).mean())
