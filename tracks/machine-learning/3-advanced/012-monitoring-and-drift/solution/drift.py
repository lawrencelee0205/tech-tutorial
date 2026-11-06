"""Lesson 012: is production still the world the model was trained on? Drift statistics from scratch."""

import numpy as np


def psi(expected: np.ndarray, actual: np.ndarray, bins: int = 10, eps: float = 1e-4) -> float:
    """Population Stability Index of one numeric feature: reference sample vs current sample.

    1. Bin edges = quantiles of `expected` (so each bin holds ~1/bins of the reference); outer edges ±inf.
    2. e, a = fraction of each sample per bin, clipped to >= eps (an empty bin would mean log(0)).
    3. PSI = sum((a - e) * ln(a / e)).
    Rule of thumb: < 0.1 stable, 0.1–0.25 moderate shift, > 0.25 major shift.
    """
    edges = np.unique(np.quantile(expected, np.linspace(0, 1, bins + 1)))
    edges[0], edges[-1] = -np.inf, np.inf
    e = np.histogram(expected, edges)[0] / len(expected)
    a = np.histogram(actual, edges)[0] / len(actual)
    e, a = np.clip(e, eps, None), np.clip(a, eps, None)
    return float(np.sum((a - e) * np.log(a / e)))


def ks_statistic(a: np.ndarray, b: np.ndarray) -> float:
    """Two-sample Kolmogorov–Smirnov statistic: the largest vertical gap between the two empirical CDFs.

    ECDF_a(x) = fraction of a that is <= x. Evaluate both ECDFs at every observed value.
    """
    a, b = np.sort(a), np.sort(b)
    points = np.concatenate([a, b])
    cdf_a = np.searchsorted(a, points, side="right") / len(a)
    cdf_b = np.searchsorted(b, points, side="right") / len(b)
    return float(np.max(np.abs(cdf_a - cdf_b)))


def status(psi_value: float, warn: float = 0.1, alert: float = 0.25) -> str:
    """"ok" below warn, "warn" from warn up to alert, "alert" at or above alert."""
    if psi_value >= alert:
        return "alert"
    if psi_value >= warn:
        return "warn"
    return "ok"


def drift_report(reference: dict[str, np.ndarray], current: dict[str, np.ndarray]) -> dict[str, dict]:
    """Per feature: {"psi": float, "ks": float, "status": str}. Features are the keys of `reference`."""
    report = {}
    for name, ref in reference.items():
        value = psi(ref, current[name])
        report[name] = {"psi": value, "ks": ks_statistic(ref, current[name]), "status": status(value)}
    return report


def rolling_accuracy(y_true: np.ndarray, y_pred: np.ndarray, window: int) -> np.ndarray:
    """Accuracy over each full window of consecutive predictions: entry i covers rows [i, i + window).

    Length len(y_true) - window + 1. Hint: a moving average of (y_true == y_pred) via np.convolve(..., "valid").
    """
    correct = (y_true == y_pred).astype(float)
    return np.convolve(correct, np.ones(window) / window, mode="valid")


def first_performance_alert(y_true, y_pred, window: int, baseline: float, tolerance: float) -> int | None:
    """Row index at which the alert would fire: the END (exclusive) of the first window whose accuracy drops below
    baseline - tolerance. None if it never fires.

    This needs labels, which in production arrive late (did the customer actually churn?), so it catches
    concept drift that input statistics can't see, but only after a delay.
    """
    below = np.flatnonzero(rolling_accuracy(y_true, y_pred, window) < baseline - tolerance)
    return int(below[0]) + window if len(below) else None
