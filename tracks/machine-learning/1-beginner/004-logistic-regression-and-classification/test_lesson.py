import numpy as np
import pytest
from sklearn.linear_model import LogisticRegression


@pytest.fixture
def m(load):
    return load("logreg")


@pytest.fixture
def data():
    """Two overlapping classes; the true log-odds are 2*x0 - 1*x1 + 0.5."""
    rng = np.random.default_rng(7)
    X = rng.normal(size=(1000, 2))
    p_true = 1 / (1 + np.exp(-(X @ np.array([2.0, -1.0]) + 0.5)))
    y = (rng.random(1000) < p_true).astype(int)
    return X, y


def test_sigmoid_is_stable(m):
    z = np.array([-1000.0, -1.0, 0.0, 1.0, 1000.0])
    with np.errstate(over="raise"):  # an overflow warning fails the test
        s = m.sigmoid(z)
    np.testing.assert_allclose(s, [0.0, 0.26894142, 0.5, 0.73105858, 1.0], atol=1e-8)


def test_log_loss(m):
    y = np.array([1, 0])
    assert m.log_loss(y, np.array([0.5, 0.5])) == pytest.approx(np.log(2))
    assert m.log_loss(y, np.array([1.0, 0.0])) == pytest.approx(0.0, abs=1e-9)
    assert np.isfinite(m.log_loss(y, np.array([0.0, 1.0])))  # confidently wrong: huge but finite


def test_gradients_match_numerical(m, data):
    X, y = data
    w, b, eps = np.array([0.3, -0.2]), 0.1, 1e-6
    dw, db = m.gradients(X, y, w, b)

    def loss(w_, b_):
        return m.log_loss(y, m.predict_proba(X, w_, b_))

    for i in range(2):
        step = np.zeros(2)
        step[i] = eps
        assert dw[i] == pytest.approx((loss(w + step, b) - loss(w - step, b)) / (2 * eps), rel=1e-4)
    assert db == pytest.approx((loss(w, b + eps) - loss(w, b - eps)) / (2 * eps), rel=1e-4)


def test_fit_matches_sklearn(m, data):
    X, y = data
    w, b, losses = m.fit(X, y)
    assert losses[-1] < losses[0]
    ref = LogisticRegression(C=1e6).fit(X, y)  # huge C = (almost) no regularization, like ours
    np.testing.assert_allclose(w, ref.coef_[0], atol=0.02)
    assert b == pytest.approx(ref.intercept_[0], abs=0.02)
    np.testing.assert_allclose(w, [2.0, -1.0], atol=0.3)  # close to the truth, given the noise


def test_threshold_trades_precision_for_recall(m, data):
    X, y = data
    w, b, _ = m.fit(X, y)
    p = m.predict_proba(X, w, b)
    t = m.threshold_for_recall(y, p, target_recall=0.95)
    assert t < 0.5  # catching 95% of positives means flagging less-certain cases too
    pred = m.predict(X, w, b, threshold=t)
    recall = pred[y == 1].mean()
    assert recall >= 0.95
    assert m.predict(X, w, b, threshold=t + 1e-9)[y == 1].mean() < 0.95  # it really is the highest
    precision_low = y[pred == 1].mean()
    precision_default = y[m.predict(X, w, b) == 1].mean()
    assert precision_low < precision_default  # the price of that recall
