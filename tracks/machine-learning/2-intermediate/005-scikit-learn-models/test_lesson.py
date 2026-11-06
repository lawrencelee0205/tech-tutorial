import numpy as np
import pytest
from sklearn.datasets import make_classification, make_moons
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler


@pytest.fixture
def m(load):
    return load("models")


def test_build_pipeline(m):
    X, y = make_classification(n_samples=300, n_features=5, random_state=0)
    X = X * [1, 10, 100, 1000, 10000]  # wildly different scales
    X_tr, X_te, y_tr, y_te = train_test_split(X, y, random_state=0)
    pipe = m.build_pipeline(LogisticRegression())
    assert isinstance(pipe.steps[0][1], StandardScaler)
    pipe.fit(X_tr, y_tr)
    assert pipe.score(X_te, y_te) > 0.8
    np.testing.assert_allclose(pipe.steps[0][1].mean_, X_tr.mean(axis=0))  # scaler saw train rows only


def test_compare_models(m):
    X, y = make_moons(n_samples=400, noise=0.25, random_state=0)
    results = m.compare_models(
        {"logreg": LogisticRegression(), "forest": RandomForestClassifier(n_estimators=50, random_state=0)},
        X, y, k=5, seed=0,
    )
    assert set(results) == {"baseline", "logreg", "forest"}
    assert results["baseline"][0] == pytest.approx(0.5)  # learned nothing
    assert results["logreg"][0] > 0.85
    assert results["forest"][0] > results["logreg"][0]  # a curved boundary beats a straight line here
    assert all(std >= 0 for _, std in results.values())
    assert m.compare_models({"logreg": LogisticRegression()}, X, y, seed=0)["logreg"] == results["logreg"]


@pytest.fixture
def pure_noise():
    """2000 random features, random labels. There is NOTHING to learn: honest accuracy must be ~50%."""
    rng = np.random.default_rng(0)
    return rng.normal(size=(100, 2000)), rng.integers(0, 2, 100)


def test_leakage_invents_signal(m, pure_noise):
    X, y = pure_noise
    assert m.leaky_cv_accuracy(X, y) > 0.75  # "we found a great model!" (we didn't)


def test_pipeline_stops_leakage(m, pure_noise):
    X, y = pure_noise
    assert 0.3 < m.honest_cv_accuracy(X, y) < 0.7
