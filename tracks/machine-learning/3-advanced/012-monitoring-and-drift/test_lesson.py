import numpy as np
import pytest
from scipy import stats


@pytest.fixture
def m(load):
    return load("drift")


def test_psi_small_example(m):
    expected = np.arange(100.0)  # deciles: 10 values per bin
    actual = np.concatenate([np.arange(50.0), np.full(50, 99.0)])  # half piled into the last bin
    e = np.full(10, 0.1)
    a = np.array([0.1] * 5 + [1e-4] * 4 + [0.5])
    assert m.psi(expected, actual) == pytest.approx(np.sum((a - e) * np.log(a / e)))


def test_psi_grows_with_shift(m):
    rng = np.random.default_rng(0)
    ref = rng.normal(size=20_000)
    same = m.psi(ref, rng.normal(size=5_000))
    small = m.psi(ref, rng.normal(0.3, 1, size=5_000))
    big = m.psi(ref, rng.normal(1.0, 1, size=5_000))
    assert same < 0.02
    assert 0.05 < small < 0.25
    assert big > 0.5
    assert m.psi(ref, rng.normal(0, 1, 5_000) * 3 + 50) > 5  # values far outside the reference range still count


def test_ks_matches_scipy(m):
    rng = np.random.default_rng(1)
    a, b = rng.normal(size=500), rng.normal(0.2, 1.3, size=700)
    assert m.ks_statistic(a, b) == pytest.approx(stats.ks_2samp(a, b).statistic)
    assert m.ks_statistic(a, a) == 0.0


def test_status_thresholds(m):
    assert [m.status(v) for v in [0.0, 0.0999, 0.1, 0.2, 0.25, 3.0]] == ["ok", "ok", "warn", "warn", "alert", "alert"]


def test_big_data_makes_every_shift_significant(m):
    """p-values answer "is there ANY difference?"; with enough rows the answer is always yes.
    Alert on effect size (PSI, KS statistic), not on p < 0.05."""
    rng = np.random.default_rng(2)
    ref, cur = rng.normal(size=200_000), rng.normal(0.03, 1, size=200_000)  # a trivial 0.03 sd shift
    assert stats.ks_2samp(ref, cur).pvalue < 1e-6  # "highly significant!"
    assert m.status(m.psi(ref, cur)) == "ok"  # ...and practically irrelevant
    assert m.ks_statistic(ref, cur) < 0.03


@pytest.fixture
def production():
    """A model trained on y = (x0 + x1 > 0). Inputs never change, but after row 3000 the world does:
    the true rule flips to y = (x0 - x1 > 0). That's concept drift."""
    rng = np.random.default_rng(3)
    X_ref, X_live = rng.normal(size=(5_000, 2)), rng.normal(size=(6_000, 2))
    y_pred = (X_live[:, 0] + X_live[:, 1] > 0).astype(int)  # the deployed model
    y_true = y_pred.copy()
    later = slice(3_000, None)
    y_true[later] = (X_live[later, 0] - X_live[later, 1] > 0).astype(int)
    return X_ref, X_live, y_true, y_pred


def test_drift_report_misses_concept_drift(m, production):
    X_ref, X_live, _, _ = production
    report = m.drift_report({"x0": X_ref[:, 0], "x1": X_ref[:, 1]}, {"x0": X_live[:, 0], "x1": X_live[:, 1]})
    assert set(report) == {"x0", "x1"}
    assert set(report["x0"]) == {"psi", "ks", "status"}
    assert all(r["status"] == "ok" for r in report.values())  # inputs look perfectly healthy

    shifted = {"x0": X_live[:, 0] + 1.0, "x1": X_live[:, 1]}  # data drift on one feature IS visible
    report = m.drift_report({"x0": X_ref[:, 0], "x1": X_ref[:, 1]}, shifted)
    assert report["x0"]["status"] == "alert" and report["x1"]["status"] == "ok"


def test_rolling_accuracy(m):
    y_true = np.array([1, 1, 0, 0, 1])
    y_pred = np.array([1, 0, 0, 1, 1])
    np.testing.assert_allclose(m.rolling_accuracy(y_true, y_pred, 2), [0.5, 0.5, 0.5, 0.5])
    np.testing.assert_allclose(m.rolling_accuracy(y_true, y_pred, 3), [2 / 3, 1 / 3, 2 / 3])


def test_performance_alert_catches_concept_drift(m, production):
    _, _, y_true, y_pred = production
    fired = m.first_performance_alert(y_true, y_pred, window=500, baseline=1.0, tolerance=0.1)
    assert fired is not None
    assert 3_000 < fired < 3_500  # after the change, within one window
    assert m.first_performance_alert(y_true[:3_000], y_pred[:3_000], 500, 1.0, 0.1) is None  # no false alarm
