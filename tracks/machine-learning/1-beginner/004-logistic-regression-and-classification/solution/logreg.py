"""Lesson 004: logistic regression with gradient descent, plus choosing a decision threshold."""

import numpy as np


def sigmoid(z: np.ndarray) -> np.ndarray:
    """1 / (1 + e^-z), squashing any number into (0, 1). Must not overflow for z = ±1000."""
    # Two forms so exp() only ever sees non-positive numbers.
    out = np.empty_like(z, dtype=float)
    pos = z >= 0
    out[pos] = 1 / (1 + np.exp(-z[pos]))
    ez = np.exp(z[~pos])
    out[~pos] = ez / (1 + ez)
    return out


def predict_proba(X: np.ndarray, w: np.ndarray, b: float) -> np.ndarray:
    """P(y = 1 | x) = sigmoid(X @ w + b)."""
    return sigmoid(X @ w + b)


def log_loss(y: np.ndarray, p: np.ndarray, eps: float = 1e-12) -> float:
    """Binary cross-entropy: -mean(y*log(p) + (1-y)*log(1-p)). Clip p to [eps, 1-eps] to avoid log(0)."""
    p = np.clip(p, eps, 1 - eps)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def gradients(X: np.ndarray, y: np.ndarray, w: np.ndarray, b: float):
    """Gradient of log_loss w.r.t. w and b. Returns (dw with shape (d,), db as float).

    Same shape as linear regression, without the 2:   error = p - y,   dw = X.T @ error / n,   db = mean(error)
    """
    error = predict_proba(X, w, b) - y
    return X.T @ error / len(X), float(error.mean())


def fit(X: np.ndarray, y: np.ndarray, lr: float = 0.5, epochs: int = 1000):
    """Gradient descent from zeros. Returns (w, b, losses) with one log loss per epoch."""
    w, b = np.zeros(X.shape[1]), 0.0
    losses = []
    for _ in range(epochs):
        dw, db = gradients(X, y, w, b)
        w -= lr * dw
        b -= lr * db
        losses.append(log_loss(y, predict_proba(X, w, b)))
    return w, b, losses


def predict(X: np.ndarray, w: np.ndarray, b: float, threshold: float = 0.5) -> np.ndarray:
    """Hard 0/1 labels: 1 where the probability is >= threshold."""
    return (predict_proba(X, w, b) >= threshold).astype(int)


def threshold_for_recall(y: np.ndarray, p: np.ndarray, target_recall: float) -> float:
    """The highest threshold that still catches at least target_recall of the positives.

    Higher threshold = fewer flags = better precision, so we want the highest one that meets the recall goal.
    Hint: sort the positives' probabilities; the answer is one of them.
    """
    pos = np.sort(p[y == 1])[::-1]  # highest first
    k = int(np.ceil(target_recall * len(pos)))  # how many positives we must catch
    return float(pos[k - 1])
