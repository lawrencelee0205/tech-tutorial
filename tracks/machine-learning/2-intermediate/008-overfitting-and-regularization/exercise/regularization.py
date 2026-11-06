"""Lesson 008: seeing overfitting, and three ways to fight it: L2 penalty, dropout, early stopping."""

import copy

import numpy as np
import torch
from torch import nn


def polynomial_features(x: np.ndarray, degree: int) -> np.ndarray:
    """x with shape (n,) -> columns [x, x², ..., x^degree], shape (n, degree). More columns = more capacity."""
    # TODO: broadcasting: x[:, None] ** np.arange(1, degree + 1)
    raise NotImplementedError


def ridge_fit(X: np.ndarray, y: np.ndarray, alpha: float):
    """Least squares + alpha * ||w||². Returns (w, b). The bias is NOT penalised.

    Center X and y first, then w = solve(XcᵀXc + alpha·I, Xcᵀyc) and b = mean(y) - mean(X) @ w.
    """
    # TODO: np.linalg.solve (never np.linalg.inv) and np.eye(n_features).
    raise NotImplementedError


def validation_curve(X_tr, y_tr, X_val, y_val, alphas):
    """Fit ridge for each alpha. Returns (train_mse_list, val_mse_list), one entry per alpha."""
    # TODO: for each alpha: ridge_fit on train, MSE on train and on validation.
    raise NotImplementedError


def make_mlp(in_dim: int, hidden: int, out_dim: int, dropout: float = 0.0) -> nn.Sequential:
    """Linear -> ReLU -> Dropout -> Linear -> ReLU -> Dropout -> Linear."""
    # TODO: nn.Sequential with nn.Dropout(dropout) after each ReLU.
    raise NotImplementedError


def train_with_early_stopping(model, X_tr, y_tr, X_val, y_val, max_epochs: int = 2000, patience: int = 50,
                              lr: float = 0.01, weight_decay: float = 0.0):
    """Full-batch regression training (Adam + MSELoss) that watches validation loss.

    Stop when val loss hasn't improved for `patience` epochs, then RESTORE the weights from the best epoch.
    Returns (history, best_epoch) where history = {"train": [...], "val": [...]}, one entry per epoch run.
    """
    # TODO: each epoch:
    #   model.train(); one optimizer step on the whole training set (lesson 007's loop, no batches)
    #   model.eval(); with torch.no_grad(): val loss
    #   append both losses (as floats) to history
    #   if val < best: remember val, epoch and copy.deepcopy(model.state_dict())
    #   elif epoch - best_epoch >= patience: break
    # After the loop: model.load_state_dict(best_state).
    raise NotImplementedError
