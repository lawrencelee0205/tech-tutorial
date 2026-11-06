"""Lesson 010: transfer learning. Pretrain a backbone on a big task, reuse it for a small one, and LoRA."""

import numpy as np
import torch
from torch import nn


# --- Given: the "pretraining world" ----------------------------------------------------------

def make_tasks(seed: int = 0, n_pretrain: int = 4000, n_train: int = 40, n_test: int = 1000, d: int = 50):
    """Two classification tasks built on the SAME hidden structure h = tanh(X @ M).

    Task A (pretraining): 10 classes, plenty of labels, like the internet-scale data behind a foundation model.
    Task B (yours): 3 classes, only `n_train` labels, like your company's small labelled set.
    Returns (X_a, y_a), (X_train, y_train), (X_test, y_test) as float32 / int64 tensors.
    """
    rng = np.random.default_rng(seed)
    M = rng.normal(size=(d, 6)) / np.sqrt(d) * 2
    proj_a, proj_b = rng.normal(size=(6, 10)), rng.normal(size=(6, 3))

    def sample(n, proj):
        X = rng.normal(size=(n, d))
        y = (np.tanh(X @ M) @ proj).argmax(axis=1)
        return torch.tensor(X, dtype=torch.float32), torch.tensor(y)

    return sample(n_pretrain, proj_a), sample(n_train, proj_b), sample(n_test, proj_b)


def build_backbone(in_dim: int = 50, hidden: int = 64, feat_dim: int = 32) -> nn.Sequential:
    """The reusable part: raw input -> a feature vector of size feat_dim."""
    return nn.Sequential(nn.Linear(in_dim, hidden), nn.ReLU(), nn.Linear(hidden, feat_dim), nn.ReLU())


def train_classifier(model, params, X, y, epochs: int, lr: float = 0.01, batch_size: int = 128, seed: int = 0):
    """Lesson 007's loop. Only the tensors in `params` are given to the optimizer, so only they change."""
    torch.manual_seed(seed)
    optimizer = torch.optim.Adam(params, lr=lr)
    loss_fn = nn.CrossEntropyLoss()
    for _ in range(epochs):
        order = torch.randperm(len(X))
        for start in range(0, len(X), batch_size):
            idx = order[start:start + batch_size]
            optimizer.zero_grad()
            loss_fn(model(X[idx]), y[idx]).backward()
            optimizer.step()
    return model


def pretrain(backbone: nn.Module, X, y, n_classes: int, feat_dim: int = 32, epochs: int = 20) -> nn.Module:
    """Train backbone + a temporary head on task A, then throw the head away and keep the backbone."""
    model = nn.Sequential(backbone, nn.Linear(feat_dim, n_classes))
    train_classifier(model, model.parameters(), X, y, epochs)
    return backbone


@torch.no_grad()
def accuracy(model: nn.Module, X, y) -> float:
    model.eval()
    return float((model(X).argmax(dim=1) == y).float().mean())


# --- Yours ---------------------------------------------------------------------------------------

def freeze(module: nn.Module) -> nn.Module:
    """Stop every parameter in `module` from being trained. Returns the module."""
    # TODO: p.requires_grad_(False) for every parameter.
    raise NotImplementedError


def count_trainable(model: nn.Module) -> int:
    """Number of individual weights that would be updated by training."""
    # TODO: sum p.numel() over parameters with p.requires_grad.
    raise NotImplementedError


def fine_tune_head(backbone: nn.Module, X, y, n_classes: int, feat_dim: int = 32, epochs: int = 200,
                   seed: int = 0) -> nn.Sequential:
    """Freeze the backbone, put a fresh nn.Linear(feat_dim, n_classes) head on top, train ONLY the head.

    Returns nn.Sequential(backbone, head). Use train_classifier with batch_size=len(X) and the head's parameters.
    """
    # TODO: torch.manual_seed(seed) (so the head's random init is reproducible); freeze; build head;
    # wrap both in nn.Sequential; train_classifier(model, head.parameters(), X, y, epochs,
    # batch_size=len(X), seed=seed).
    raise NotImplementedError


class LoRALinear(nn.Module):
    """Wraps a frozen nn.Linear and learns a low-rank update:  y = base(x) + (x Aᵀ Bᵀ) * (alpha / r).

    A: (r, in_features), small random.   B: (out_features, r), zeros, so at the start the output equals base's.
    Trainable weights: r * (in + out) instead of in * out.
    """

    def __init__(self, base: nn.Linear, r: int = 4, alpha: float = 8.0):
        super().__init__()
        # TODO: self.base = freeze(base); self.scale = alpha / r;
        # self.A = nn.Parameter(torch.randn(r, base.in_features) * 0.01);
        # self.B = nn.Parameter(torch.zeros(base.out_features, r)).
        raise NotImplementedError

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # TODO
        raise NotImplementedError

    def merged_weight(self) -> torch.Tensor:
        """W + (B @ A) * scale: fold the adapter into one ordinary weight matrix for zero-overhead serving."""
        # TODO
        raise NotImplementedError
