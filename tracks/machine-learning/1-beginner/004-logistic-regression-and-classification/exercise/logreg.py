"""Lesson 004: logistic regression with gradient descent, plus choosing a decision threshold."""

import numpy as np


def sigmoid(z: np.ndarray) -> np.ndarray:
    """1 / (1 + e^-z), squashing any number into (0, 1). Must not overflow for z = ±1000."""
    # TODO: the naive formula overflows for very negative z. Use two forms so exp() only sees
    # non-positive numbers: for z >= 0, 1 / (1 + exp(-z)); for z < 0, exp(z) / (1 + exp(z)).
    raise NotImplementedError


def predict_proba(X: np.ndarray, w: np.ndarray, b: float) -> np.ndarray:
    """P(y = 1 | x) = sigmoid(X @ w + b)."""
    # TODO
    raise NotImplementedError


def log_loss(y: np.ndarray, p: np.ndarray, eps: float = 1e-12) -> float:
    """Binary cross-entropy: -mean(y*log(p) + (1-y)*log(1-p)). Clip p to [eps, 1-eps] to avoid log(0)."""
    # TODO: np.clip, then the formula.
    raise NotImplementedError


def gradients(X: np.ndarray, y: np.ndarray, w: np.ndarray, b: float):
    """Gradient of log_loss w.r.t. w and b. Returns (dw with shape (d,), db as float).

    Same shape as linear regression, without the 2:   error = p - y,   dw = X.T @ error / n,   db = mean(error)
    """
    # TODO
    raise NotImplementedError


def fit(X: np.ndarray, y: np.ndarray, lr: float = 0.5, epochs: int = 1000):
    """Gradient descent from zeros. Returns (w, b, losses) with one log loss per epoch."""
    # TODO: the same loop as lesson 002's fit, with this lesson's gradients and loss.
    raise NotImplementedError


def predict(X: np.ndarray, w: np.ndarray, b: float, threshold: float = 0.5) -> np.ndarray:
    """Hard 0/1 labels: 1 where the probability is >= threshold."""
    # TODO
    raise NotImplementedError


def threshold_for_recall(y: np.ndarray, p: np.ndarray, target_recall: float) -> float:
    """The highest threshold that still catches at least target_recall of the positives.

    Higher threshold = fewer flags = better precision, so we want the highest one that meets the recall goal.
    Hint: sort the positives' probabilities; the answer is one of them.
    """
    # TODO: sort p[y == 1] from high to low; you must catch k = ceil(target_recall * n_pos) of them;
    # the k-th highest probability is the threshold (predict uses >=, so it is caught).
    raise NotImplementedError
