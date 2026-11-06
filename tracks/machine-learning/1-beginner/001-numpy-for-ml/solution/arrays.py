"""Lesson 001: the numpy operations every ML pipeline is built from. No Python loops over rows."""

import numpy as np


def standardize(X: np.ndarray) -> np.ndarray:
    """Scale each column to mean 0 and std 1. Columns with std 0 become all zeros."""
    mean = X.mean(axis=0)
    std = X.std(axis=0)
    std = np.where(std == 0, 1.0, std)
    return (X - mean) / std


def train_test_split(X: np.ndarray, y: np.ndarray, test_ratio: float, seed: int = 0):
    """Shuffle rows (same order for X and y) and split. Returns X_train, X_test, y_train, y_test."""
    rng = np.random.default_rng(seed)
    order = rng.permutation(len(X))
    n_test = int(round(len(X) * test_ratio))
    test_idx, train_idx = order[:n_test], order[n_test:]
    return X[train_idx], X[test_idx], y[train_idx], y[test_idx]


def one_hot(labels: np.ndarray, num_classes: int) -> np.ndarray:
    """[2, 0] with 3 classes -> [[0, 0, 1], [1, 0, 0]] (float)."""
    return np.eye(num_classes)[labels]


def pairwise_distances(A: np.ndarray, B: np.ndarray) -> np.ndarray:
    """Euclidean distance between every row of A (n, d) and every row of B (m, d) -> (n, m).

    Use broadcasting: A[:, None, :] - B[None, :, :] has shape (n, m, d).
    """
    diff = A[:, None, :] - B[None, :, :]
    return np.sqrt((diff**2).sum(axis=-1))
