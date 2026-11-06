"""Lesson 006: turning messy columns (numbers with gaps, categories, text) into a model-ready matrix.

Every transform is split into fit (learn from TRAINING rows) and transform (apply to any rows).
"""

import re

import numpy as np
from sklearn.metrics import roc_auc_score


def fit_median_imputer(X: np.ndarray) -> np.ndarray:
    """Per-column median, ignoring NaNs. Shape (d,)."""
    return np.nanmedian(X, axis=0)


def impute(X: np.ndarray, medians: np.ndarray) -> np.ndarray:
    """Fill NaNs with the learned medians and append one 0/1 "was missing" column per feature -> (n, 2d).

    The indicator matters: "income not provided" is often itself predictive.
    """
    missing = np.isnan(X)
    filled = np.where(missing, medians, X)
    return np.hstack([filled, missing.astype(float)])


def fit_categories(values: list[str]) -> list[str]:
    """Sorted list of the distinct categories seen in training."""
    return sorted(set(values))


def one_hot_encode(values: list[str], categories: list[str]) -> np.ndarray:
    """(n, len(categories)) 0/1 matrix. A category never seen in training becomes an all-zero row (no crash)."""
    index = {c: i for i, c in enumerate(categories)}
    out = np.zeros((len(values), len(categories)))
    for row, v in enumerate(values):
        if v in index:
            out[row, index[v]] = 1.0
    return out


def tokenize(doc: str) -> list[str]:
    """Lowercase words: "Refund NOT received!!" -> ["refund", "not", "received"]."""
    return re.findall(r"\w+", doc.lower())


def build_vocabulary(docs: list[str], min_count: int = 1) -> dict[str, int]:
    """Map each word that appears at least min_count times (over all docs) to a column index, in sorted order."""
    counts: dict[str, int] = {}
    for doc in docs:
        for word in tokenize(doc):
            counts[word] = counts.get(word, 0) + 1
    kept = sorted(w for w, c in counts.items() if c >= min_count)
    return {w: i for i, w in enumerate(kept)}


def bag_of_words(docs: list[str], vocab: dict[str, int]) -> np.ndarray:
    """(n_docs, len(vocab)) word counts. Words outside the vocabulary are ignored."""
    out = np.zeros((len(docs), len(vocab)))
    for row, doc in enumerate(docs):
        for word in tokenize(doc):
            if word in vocab:
                out[row, vocab[word]] += 1
    return out


def suspicious_features(X: np.ndarray, y: np.ndarray, threshold: float = 0.95) -> list[int]:
    """Indices of columns that, ALONE, separate the classes almost perfectly (single-feature AUC >= threshold).

    AUC 0.02 is as suspicious as 0.98 (just flipped), so use max(auc, 1 - auc).
    Real problems are rarely that easy: such a column is usually leaking the answer.
    """
    flagged = []
    for j in range(X.shape[1]):
        auc = roc_auc_score(y, X[:, j])
        if max(auc, 1 - auc) >= threshold:
            flagged.append(j)
    return flagged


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
