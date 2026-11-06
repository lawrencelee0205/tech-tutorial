"""Lesson 008: seeing overfitting, and three ways to fight it: L2 penalty, dropout, early stopping."""

import copy

import numpy as np
import torch
from torch import nn


def polynomial_features(x: np.ndarray, degree: int) -> np.ndarray:
    """x with shape (n,) -> columns [x, x², ..., x^degree], shape (n, degree). More columns = more capacity."""
    return x[:, None] ** np.arange(1, degree + 1)


def ridge_fit(X: np.ndarray, y: np.ndarray, alpha: float):
    """Least squares + alpha * ||w||². Returns (w, b). The bias is NOT penalised.

    Center X and y first, then w = solve(XcᵀXc + alpha·I, Xcᵀyc) and b = mean(y) - mean(X) @ w.
    """
    x_mean, y_mean = X.mean(axis=0), y.mean()
    Xc, yc = X - x_mean, y - y_mean
    w = np.linalg.solve(Xc.T @ Xc + alpha * np.eye(X.shape[1]), Xc.T @ yc)
    return w, float(y_mean - x_mean @ w)


def validation_curve(X_tr, y_tr, X_val, y_val, alphas):
    """Fit ridge for each alpha. Returns (train_mse_list, val_mse_list), one entry per alpha."""
    train_err, val_err = [], []
    for alpha in alphas:
        w, b = ridge_fit(X_tr, y_tr, alpha)
        train_err.append(float(np.mean((X_tr @ w + b - y_tr) ** 2)))
        val_err.append(float(np.mean((X_val @ w + b - y_val) ** 2)))
    return train_err, val_err


def make_mlp(in_dim: int, hidden: int, out_dim: int, dropout: float = 0.0) -> nn.Sequential:
    """Linear -> ReLU -> Dropout -> Linear -> ReLU -> Dropout -> Linear."""
    return nn.Sequential(
        nn.Linear(in_dim, hidden), nn.ReLU(), nn.Dropout(dropout),
        nn.Linear(hidden, hidden), nn.ReLU(), nn.Dropout(dropout),
        nn.Linear(hidden, out_dim),
    )


def train_with_early_stopping(model, X_tr, y_tr, X_val, y_val, max_epochs: int = 2000, patience: int = 50,
                              lr: float = 0.01, weight_decay: float = 0.0):
    """Full-batch regression training (Adam + MSELoss) that watches validation loss.

    Stop when val loss hasn't improved for `patience` epochs, then RESTORE the weights from the best epoch.
    Returns (history, best_epoch) where history = {"train": [...], "val": [...]}, one entry per epoch run.
    """
    optimizer = torch.optim.Adam(model.parameters(), lr=lr, weight_decay=weight_decay)
    loss_fn = nn.MSELoss()
    history = {"train": [], "val": []}
    best_val, best_epoch, best_state = float("inf"), 0, None
    for epoch in range(max_epochs):
        model.train()
        optimizer.zero_grad()
        loss = loss_fn(model(X_tr), y_tr)
        loss.backward()
        optimizer.step()

        model.eval()
        with torch.no_grad():
            val = loss_fn(model(X_val), y_val).item()
        history["train"].append(loss.item())
        history["val"].append(val)

        if val < best_val:
            best_val, best_epoch, best_state = val, epoch, copy.deepcopy(model.state_dict())
        elif epoch - best_epoch >= patience:
            break
    model.load_state_dict(best_state)
    return history, best_epoch
