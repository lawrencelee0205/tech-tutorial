"""Lesson 003: classification metrics and cross-validation from scratch. Labels are 0/1 numpy arrays."""

import numpy as np


def confusion_matrix(y_true: np.ndarray, y_pred: np.ndarray) -> np.ndarray:
    """2x2 counts laid out as [[TN, FP], [FN, TP]] (rows = actual, columns = predicted)."""
    # TODO: count each cell with boolean masks, e.g. np.sum((y_true == 1) & (y_pred == 1)).
    raise NotImplementedError


def accuracy(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    """Fraction of predictions that are correct."""
    # TODO
    raise NotImplementedError


def precision_recall_f1(y_true: np.ndarray, y_pred: np.ndarray):
    """Returns (precision, recall, f1) for the positive class. Any 0/0 is defined as 0.0.

    precision = TP / (TP + FP)   "when I say positive, how often am I right?"
    recall    = TP / (TP + FN)   "of the real positives, how many did I find?"
    f1        = 2 * p * r / (p + r)
    """
    # TODO: unpack confusion_matrix(); guard every division against a zero denominator.
    raise NotImplementedError


def roc_auc(y_true: np.ndarray, scores: np.ndarray) -> float:
    """Probability that a random positive gets a higher score than a random negative (ties count 0.5).

    Compare every positive score with every negative score (broadcasting, like lesson 001).
    """
    # TODO: pos = scores[y_true == 1], neg = scores[y_true == 0];
    # count pos[:, None] > neg[None, :] plus half the ties, divide by len(pos) * len(neg).
    raise NotImplementedError


def stratified_kfold(y: np.ndarray, k: int, seed: int = 0):
    """Split indices into k folds that each keep the overall class ratio.

    Returns a list of k (train_idx, test_idx) pairs. Every index appears in exactly one test fold.
    """
    # TODO: for each class label, shuffle its indices (rng.permutation) and deal them out
    # with np.array_split(idx, k). Fold i's test set = its share of every class;
    # its train set = all other indices (np.setdiff1d).
    raise NotImplementedError


def cross_validate(fit_predict, X: np.ndarray, y: np.ndarray, k: int = 5, seed: int = 0):
    """Score a model with stratified k-fold CV. Returns a list of k F1 scores (one per fold).

    fit_predict(X_train, y_train, X_test) -> y_pred trains a fresh model and predicts the test fold.
    """
    # TODO: loop over stratified_kfold(); call fit_predict on each split; score with F1.
    raise NotImplementedError
