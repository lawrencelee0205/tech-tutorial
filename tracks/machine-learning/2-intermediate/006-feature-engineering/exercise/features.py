"""Lesson 006: turning messy columns (numbers with gaps, categories, text) into a model-ready matrix.

Every transform is split into fit (learn from TRAINING rows) and transform (apply to any rows).
"""

import re

import numpy as np
from sklearn.metrics import roc_auc_score


def fit_median_imputer(X: np.ndarray) -> np.ndarray:
    """Per-column median, ignoring NaNs. Shape (d,)."""
    # TODO: there's a numpy function that ignores NaNs.
    raise NotImplementedError


def impute(X: np.ndarray, medians: np.ndarray) -> np.ndarray:
    """Fill NaNs with the learned medians and append one 0/1 "was missing" column per feature -> (n, 2d).

    The indicator matters: "income not provided" is often itself predictive.
    """
    # TODO: missing = np.isnan(X); np.where(missing, medians, X) broadcasts the medians per column;
    # np.hstack the filled matrix with missing.astype(float).
    raise NotImplementedError


def fit_categories(values: list[str]) -> list[str]:
    """Sorted list of the distinct categories seen in training."""
    # TODO
    raise NotImplementedError


def one_hot_encode(values: list[str], categories: list[str]) -> np.ndarray:
    """(n, len(categories)) 0/1 matrix. A category never seen in training becomes an all-zero row (no crash)."""
    # TODO: build {category: column} once, then set out[row, column] = 1 for known values only.
    raise NotImplementedError


def tokenize(doc: str) -> list[str]:
    """Lowercase words: "Refund NOT received!!" -> ["refund", "not", "received"]."""
    # TODO: re.findall(r"\w+", ...) on the lowercased doc.
    raise NotImplementedError


def build_vocabulary(docs: list[str], min_count: int = 1) -> dict[str, int]:
    """Map each word that appears at least min_count times (over all docs) to a column index, in sorted order."""
    # TODO: count words across all docs, keep those with count >= min_count, sort, enumerate.
    raise NotImplementedError


def bag_of_words(docs: list[str], vocab: dict[str, int]) -> np.ndarray:
    """(n_docs, len(vocab)) word counts. Words outside the vocabulary are ignored."""
    # TODO
    raise NotImplementedError


def suspicious_features(X: np.ndarray, y: np.ndarray, threshold: float = 0.95) -> list[int]:
    """Indices of columns that, ALONE, separate the classes almost perfectly (single-feature AUC >= threshold).

    AUC 0.02 is as suspicious as 0.98 (just flipped), so use max(auc, 1 - auc).
    Real problems are rarely that easy: such a column is usually leaking the answer.
    """
    # TODO: for each column j, auc = roc_auc_score(y, X[:, j]) (or your lesson 003 roc_auc).
    raise NotImplementedError


class Preprocessor:
    """Glues the pieces together: numeric (impute + standardize), one categorical column, one text column.

    (Given: this is what sklearn's ColumnTransformer does for you.)
    """

    def fit(self, numeric: np.ndarray, category: list[str], text: list[str], min_count: int = 2):
        self.medians = fit_median_imputer(numeric)
        filled = impute(numeric, self.medians)
        self.mean, self.std = filled.mean(axis=0), filled.std(axis=0)
        self.std[self.std == 0] = 1.0
        self.categories = fit_categories(category)
        self.vocab = build_vocabulary(text, min_count)
        return self

    def transform(self, numeric: np.ndarray, category: list[str], text: list[str]) -> np.ndarray:
        num = (impute(numeric, self.medians) - self.mean) / self.std
        return np.hstack([num, one_hot_encode(category, self.categories), bag_of_words(text, self.vocab)])
