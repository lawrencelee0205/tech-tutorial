import numpy as np
import pytest


@pytest.fixture
def m(load):
    return load("linreg")


@pytest.fixture
def data():
    """y = 3*x0 - 2*x1 + 5 + small noise."""
    rng = np.random.default_rng(42)
    X = rng.normal(size=(500, 2))
    y = X @ np.array([3.0, -2.0]) + 5.0 + rng.normal(scale=0.1, size=500)
    return X, y


def test_predict_and_mse(m):
    X = np.array([[1.0, 2.0], [3.0, 4.0]])
    y_hat = m.predict(X, np.array([1.0, 1.0]), 0.5)
    np.testing.assert_allclose(y_hat, [3.5, 7.5])
    assert m.mse(np.array([1.0, 2.0]), np.array([1.0, 4.0])) == pytest.approx(2.0)


def test_gradients_match_numerical(m, data):
    X, y = data
    w, b, eps = np.array([0.5, 0.5]), 1.0, 1e-6
    dw, db = m.gradients(X, y, w, b)
    for i in range(2):
        step = np.zeros(2)
        step[i] = eps
        numeric = (m.mse(y, m.predict(X, w + step, b)) - m.mse(y, m.predict(X, w - step, b))) / (2 * eps)
        assert dw[i] == pytest.approx(numeric, rel=1e-4)
    numeric_b = (m.mse(y, m.predict(X, w, b + eps)) - m.mse(y, m.predict(X, w, b - eps))) / (2 * eps)
    assert db == pytest.approx(numeric_b, rel=1e-4)


def test_fit_recovers_weights(m, data):
    X, y = data
    w, b, losses = m.fit(X, y, lr=0.1, epochs=500)
    np.testing.assert_allclose(w, [3.0, -2.0], atol=0.05)
    assert b == pytest.approx(5.0, abs=0.05)
    assert len(losses) == 500
    assert losses[-1] < losses[0] / 100


def test_fit_matches_closed_form(m, data):
    X, y = data
    w, b, _ = m.fit(X, y)
    w_exact, b_exact = m.fit_closed_form(X, y)
    np.testing.assert_allclose(w, w_exact, atol=1e-3)
    assert b == pytest.approx(b_exact, abs=1e-3)
