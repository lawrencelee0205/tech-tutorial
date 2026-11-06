"""Lesson 003: classification metrics and cross-validation from scratch. Labels are 0/1 numpy arrays."""

import numpy as np


def confusion_matrix(y_true: np.ndarray, y_pred: np.ndarray) -> np.ndarray:
    """2x2 counts laid out as [[TN, FP], [FN, TP]] (rows = actual, columns = predicted)."""
    tp = np.sum((y_true == 1) & (y_pred == 1))
    tn = np.sum((y_true == 0) & (y_pred == 0))
    fp = np.sum((y_true == 0) & (y_pred == 1))
    fn = np.sum((y_true == 1) & (y_pred == 0))
    return np.array([[tn, fp], [fn, tp]])


def accuracy(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    """Fraction of predictions that are correct."""
    return float(np.mean(y_true == y_pred))


def precision_recall_f1(y_true: np.ndarray, y_pred: np.ndarray):
    """Returns (precision, recall, f1) for the positive class. Any 0/0 is defined as 0.0.

    precision = TP / (TP + FP)   "when I say positive, how often am I right?"
    recall    = TP / (TP + FN)   "of the real positives, how many did I find?"
    f1        = 2 * p * r / (p + r)
    """
    (_, fp), (fn, tp) = confusion_matrix(y_true, y_pred)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return float(precision), float(recall), float(f1)


def roc_auc(y_true: np.ndarray, scores: np.ndarray) -> float:
    """Probability that a random positive gets a higher score than a random negative (ties count 0.5).

    Compare every positive score with every negative score (broadcasting, like lesson 001).
    """
    pos = scores[y_true == 1]
    neg = scores[y_true == 0]
    greater = (pos[:, None] > neg[None, :]).sum()
    ties = (pos[:, None] == neg[None, :]).sum()
    return float((greater + 0.5 * ties) / (len(pos) * len(neg)))


def stratified_kfold(y: np.ndarray, k: int, seed: int = 0):
    """Split indices into k folds that each keep the overall class ratio.

    Returns a list of k (train_idx, test_idx) pairs. Every index appears in exactly one test fold.
    """
    rng = np.random.default_rng(seed)
    folds = [[] for _ in range(k)]
    for label in np.unique(y):
        idx = rng.permutation(np.flatnonzero(y == label))
        for i, chunk in enumerate(np.array_split(idx, k)):
            folds[i].extend(chunk)
    all_idx = np.arange(len(y))
    result = []
    for fold in folds:
        test_idx = np.sort(np.array(fold, dtype=int))
        train_idx = np.setdiff1d(all_idx, test_idx)
        result.append((train_idx, test_idx))
    return result


def cross_validate(fit_predict, X: np.ndarray, y: np.ndarray, k: int = 5, seed: int = 0):
    """Score a model with stratified k-fold CV. Returns a list of k F1 scores (one per fold).

    fit_predict(X_train, y_train, X_test) -> y_pred trains a fresh model and predicts the test fold.
    """
    scores = []
    for train_idx, test_idx in stratified_kfold(y, k, seed):
        y_pred = fit_predict(X[train_idx], y[train_idx], X[test_idx])
        scores.append(precision_recall_f1(y[test_idx], y_pred)[2])
    return scores
