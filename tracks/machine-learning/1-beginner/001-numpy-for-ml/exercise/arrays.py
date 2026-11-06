"""Lesson 001: the numpy operations every ML pipeline is built from. No Python loops over rows."""

import numpy as np


def standardize(X: np.ndarray) -> np.ndarray:
    """Scale each column to mean 0 and std 1. Columns with std 0 become all zeros."""
    # TODO: X.mean(axis=0), X.std(axis=0); avoid dividing by zero with np.where.
    raise NotImplementedError


def train_test_split(X: np.ndarray, y: np.ndarray, test_ratio: float, seed: int = 0):
    """Shuffle rows (same order for X and y) and split. Returns X_train, X_test, y_train, y_test."""
    # TODO: rng = np.random.default_rng(seed); order = rng.permutation(len(X));
    # the first round(len * test_ratio) shuffled indices are the test set.
    raise NotImplementedError


def one_hot(labels: np.ndarray, num_classes: int) -> np.ndarray:
    """[2, 0] with 3 classes -> [[0, 0, 1], [1, 0, 0]] (float)."""
    # TODO: hint: index into an identity matrix.
    raise NotImplementedError


def pairwise_distances(A: np.ndarray, B: np.ndarray) -> np.ndarray:
    """Euclidean distance between every row of A (n, d) and every row of B (m, d) -> (n, m).

    Use broadcasting: A[:, None, :] - B[None, :, :] has shape (n, m, d).
    """
    # TODO: no loops. Broadcast, square, sum over the last axis, sqrt.
    raise NotImplementedError
