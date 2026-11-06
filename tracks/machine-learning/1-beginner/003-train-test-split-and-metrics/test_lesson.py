import numpy as np
import pytest
from sklearn import metrics as skm


@pytest.fixture
def m(load):
    return load("metrics")


@pytest.fixture
def imbalanced():
    """1000 samples, only 5% positive. The positive class is the one we care about (fraud, disease...)."""
    rng = np.random.default_rng(0)
    y = (rng.random(1000) < 0.05).astype(int)
    X = rng.normal(size=(1000, 2)) + y[:, None] * 2.0  # positives are shifted, so they're learnable
    return X, y


def test_confusion_matrix(m):
    y_true = np.array([1, 1, 1, 0, 0, 0, 0, 1])
    y_pred = np.array([1, 0, 1, 0, 1, 0, 0, 1])
    np.testing.assert_array_equal(m.confusion_matrix(y_true, y_pred), [[3, 1], [1, 3]])


def test_precision_recall_f1_match_sklearn(m):
    rng = np.random.default_rng(1)
    y_true, y_pred = rng.integers(0, 2, 200), rng.integers(0, 2, 200)
    p, r, f1 = m.precision_recall_f1(y_true, y_pred)
    assert p == pytest.approx(skm.precision_score(y_true, y_pred))
    assert r == pytest.approx(skm.recall_score(y_true, y_pred))
    assert f1 == pytest.approx(skm.f1_score(y_true, y_pred))
    assert m.accuracy(y_true, y_pred) == pytest.approx(skm.accuracy_score(y_true, y_pred))


def test_accuracy_lies_on_imbalanced_data(m, imbalanced):
    _, y = imbalanced
    always_negative = np.zeros_like(y)
    assert m.accuracy(y, always_negative) > 0.94  # looks great...
    assert m.precision_recall_f1(y, always_negative) == (0.0, 0.0, 0.0)  # ...finds nothing


def test_roc_auc(m):
    rng = np.random.default_rng(2)
    y = rng.integers(0, 2, 300)
    scores = rng.normal(size=300) + y  # informative but noisy
    assert m.roc_auc(y, scores) == pytest.approx(skm.roc_auc_score(y, scores))
    assert m.roc_auc(np.array([0, 0, 1, 1]), np.array([0.1, 0.2, 0.8, 0.9])) == 1.0
    assert m.roc_auc(np.array([0, 1]), np.array([0.5, 0.5])) == 0.5  # ties count half


def test_stratified_kfold(m, imbalanced):
    _, y = imbalanced
    folds = m.stratified_kfold(y, k=5, seed=0)
    assert len(folds) == 5
    all_test = np.concatenate([test for _, test in folds])
    assert sorted(all_test) == list(range(len(y)))  # each sample tested exactly once
    for train, test in folds:
        assert len(np.intersect1d(train, test)) == 0
        assert y[test].mean() == pytest.approx(y.mean(), abs=0.01)  # class ratio preserved


def test_cross_validate(m, imbalanced):
    X, y = imbalanced

    def threshold_on_feature_sum(X_train, y_train, X_test):
        # a tiny "model": pick the cut halfway between the two class means of x0 + x1
        s = X_train.sum(axis=1)
        cut = (s[y_train == 0].mean() + s[y_train == 1].mean()) / 2
        return (X_test.sum(axis=1) > cut).astype(int)

    scores = m.cross_validate(threshold_on_feature_sum, X, y, k=5)
    assert len(scores) == 5
    assert 0.2 < np.mean(scores) < 0.9
