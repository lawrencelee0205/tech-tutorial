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
    # TODO: one line with make_pipeline.
    raise NotImplementedError


def compare_models(models: dict, X: np.ndarray, y: np.ndarray, k: int = 5, seed: int = 0) -> dict:
    """Cross-validate every model on the *same* folds. Returns {name: (mean_score, std_score)}.

    Wrap each model in build_pipeline, score with "roc_auc", and include a "baseline"
    entry: DummyClassifier(strategy="prior"), the model that learned nothing.
    """
    # TODO: cv = StratifiedKFold(n_splits=k, shuffle=True, random_state=seed), created once and
    # reused for every model; cross_val_score(pipeline, X, y, cv=cv, scoring="roc_auc").
    raise NotImplementedError


def leaky_cv_accuracy(X: np.ndarray, y: np.ndarray, n_features: int = 20, seed: int = 0) -> float:
    """THE WRONG WAY: pick the n_features most label-correlated columns using ALL rows, then cross-validate.

    Mean accuracy over 5 stratified folds of LogisticRegression on the pre-selected columns.
    """
    # TODO: SelectKBest(f_classif, k=n_features).fit_transform(X, y), then cross_val_score
    # with LogisticRegression() and a shuffled StratifiedKFold(5, random_state=seed).
    raise NotImplementedError


def honest_cv_accuracy(X: np.ndarray, y: np.ndarray, n_features: int = 20, seed: int = 0) -> float:
    """THE RIGHT WAY: the same steps, but feature selection lives inside the pipeline, so each fold
    selects features using its own training rows only."""
    # TODO: make_pipeline(SelectKBest(...), LogisticRegression()) and cross-validate the pipeline.
    raise NotImplementedError
