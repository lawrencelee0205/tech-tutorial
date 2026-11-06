"""Lesson 002: linear regression trained with gradient descent, checked against the exact solution."""

import numpy as np


def predict(X: np.ndarray, w: np.ndarray, b: float) -> np.ndarray:
    """y_hat = X @ w + b. X: (n, d), w: (d,) -> (n,)."""
    # TODO
    raise NotImplementedError


def mse(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    """Mean squared error."""
    # TODO
    raise NotImplementedError


def gradients(X: np.ndarray, y: np.ndarray, w: np.ndarray, b: float):
    """Gradient of the MSE with respect to w and b. Returns (dw with shape (d,), db as float).

    With error = y_hat - y:   dw = (2/n) * X.T @ error,   db = (2/n) * sum(error)
    """
    # TODO: compute error with predict(), then apply the two formulas above.
    raise NotImplementedError


def fit(X: np.ndarray, y: np.ndarray, lr: float = 0.1, epochs: int = 500):
    """Gradient descent from w = 0, b = 0. Returns (w, b, losses) with one loss per epoch."""
    # TODO: start at zeros; each epoch: get gradients, step w and b by -lr * gradient,
    # record the MSE.
    raise NotImplementedError


def fit_closed_form(X: np.ndarray, y: np.ndarray):
    """Exact least-squares answer, for comparison. Returns (w, b)."""
    X1 = np.column_stack([X, np.ones(len(X))])  # extra column of 1s learns the bias
    coef, *_ = np.linalg.lstsq(X1, y, rcond=None)
    return coef[:-1], float(coef[-1])
