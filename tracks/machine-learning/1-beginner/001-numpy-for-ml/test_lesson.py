import numpy as np
import pytest


@pytest.fixture
def m(load):
    return load("arrays")


def test_standardize(m):
    X = np.array([[1.0, 10.0, 5.0], [2.0, 20.0, 5.0], [3.0, 30.0, 5.0]])
    Z = m.standardize(X)
    np.testing.assert_allclose(Z.mean(axis=0), [0, 0, 0], atol=1e-12)
    np.testing.assert_allclose(Z[:, :2].std(axis=0), [1, 1])
    np.testing.assert_array_equal(Z[:, 2], [0, 0, 0])


def test_train_test_split(m):
    X = np.arange(100).reshape(50, 2)
    y = np.arange(50)
    X_tr, X_te, y_tr, y_te = m.train_test_split(X, y, test_ratio=0.2, seed=1)
    assert X_tr.shape == (40, 2) and X_te.shape == (10, 2)
    np.testing.assert_array_equal(X_te[:, 0] // 2, y_te)  # rows stay paired with labels
    assert sorted(np.concatenate([y_tr, y_te])) == list(range(50))
    assert not np.array_equal(y_te, np.arange(10)), "rows should be shuffled"
    again = m.train_test_split(X, y, test_ratio=0.2, seed=1)
    np.testing.assert_array_equal(again[3], y_te)  # same seed, same split


def test_one_hot(m):
    np.testing.assert_array_equal(m.one_hot(np.array([2, 0, 1]), 3), [[0, 0, 1], [1, 0, 0], [0, 1, 0]])


def test_pairwise_distances(m):
    rng = np.random.default_rng(0)
    A, B = rng.normal(size=(5, 3)), rng.normal(size=(4, 3))
    D = m.pairwise_distances(A, B)
    assert D.shape == (5, 4)
    expected = [[np.linalg.norm(a - b) for b in B] for a in A]
    np.testing.assert_allclose(D, expected)
