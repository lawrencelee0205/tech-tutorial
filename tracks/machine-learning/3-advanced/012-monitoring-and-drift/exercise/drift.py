"""Lesson 012: is production still the world the model was trained on? Drift statistics from scratch."""

import numpy as np


def psi(expected: np.ndarray, actual: np.ndarray, bins: int = 10, eps: float = 1e-4) -> float:
    """Population Stability Index of one numeric feature: reference sample vs current sample.

    1. Bin edges = quantiles of `expected` (so each bin holds ~1/bins of the reference); outer edges ±inf.
    2. e, a = fraction of each sample per bin, clipped to >= eps (an empty bin would mean log(0)).
    3. PSI = sum((a - e) * ln(a / e)).
    Rule of thumb: < 0.1 stable, 0.1–0.25 moderate shift, > 0.25 major shift.
    """
    # TODO: edges = np.unique(np.quantile(expected, np.linspace(0, 1, bins + 1))), then set
    # edges[0] = -np.inf and edges[-1] = np.inf so current values outside the reference range still count.
    # np.histogram(x, edges)[0] / len(x) gives the fractions.
    raise NotImplementedError


def ks_statistic(a: np.ndarray, b: np.ndarray) -> float:
    """Two-sample Kolmogorov–Smirnov statistic: the largest vertical gap between the two empirical CDFs.

    ECDF_a(x) = fraction of a that is <= x. Evaluate both ECDFs at every observed value.
    """
    # TODO: sort both; points = all values from both; ECDF via
    # np.searchsorted(sorted_a, points, side="right") / len(a); max absolute difference.
    raise NotImplementedError


def status(psi_value: float, warn: float = 0.1, alert: float = 0.25) -> str:
    """"ok" below warn, "warn" from warn up to alert, "alert" at or above alert."""
    # TODO
    raise NotImplementedError


def drift_report(reference: dict[str, np.ndarray], current: dict[str, np.ndarray]) -> dict[str, dict]:
    """Per feature: {"psi": float, "ks": float, "status": str}. Features are the keys of `reference`."""
    # TODO
    raise NotImplementedError


def rolling_accuracy(y_true: np.ndarray, y_pred: np.ndarray, window: int) -> np.ndarray:
    """Accuracy over each full window of consecutive predictions: entry i covers rows [i, i + window).

    Length len(y_true) - window + 1. Hint: a moving average of (y_true == y_pred) via np.convolve(..., "valid").
    """
    # TODO
    raise NotImplementedError


def first_performance_alert(y_true, y_pred, window: int, baseline: float, tolerance: float) -> int | None:
    """Row index at which the alert would fire: the END (exclusive) of the first window whose accuracy drops below
    baseline - tolerance. None if it never fires.

    This needs labels, which in production arrive late (did the customer actually churn?), so it catches
    concept drift that input statistics can't see, but only after a delay.
    """
    # TODO: np.flatnonzero(rolling < baseline - tolerance); first index + window, or None.
    raise NotImplementedError
