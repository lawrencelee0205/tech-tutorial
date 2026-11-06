"""Lesson 007: tensors, autograd, nn.Module and the training loop, on a dataset a straight line can't solve."""

import numpy as np
import torch
from torch import nn


def derivative(f, x: float) -> float:
    """df/dx at x, computed by autograd (no formulas, no finite differences)."""
    t = torch.tensor(x, dtype=torch.float64, requires_grad=True)
    f(t).backward()
    return float(t.grad)


def to_tensors(X: np.ndarray, y: np.ndarray):
    """numpy -> torch: features as float32 (n, d), class labels as int64 (n,) (what CrossEntropyLoss expects)."""
    return torch.as_tensor(X, dtype=torch.float32), torch.as_tensor(y, dtype=torch.int64)


class MLP(nn.Module):
    """in_dim -> hidden -> ReLU -> hidden -> ReLU -> n_classes. Outputs raw scores (logits), not probabilities."""

    def __init__(self, in_dim: int, hidden: int, n_classes: int):
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(in_dim, hidden),
            nn.ReLU(),
            nn.Linear(hidden, hidden),
            nn.ReLU(),
            nn.Linear(hidden, n_classes),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.net(x)


def train(model: nn.Module, X: torch.Tensor, y: torch.Tensor, epochs: int = 200, lr: float = 0.01,
          batch_size: int = 64, seed: int = 0) -> list[float]:
    """Mini-batch training with Adam and CrossEntropyLoss. Returns the mean training loss of each epoch.

    The five lines inside the loop are the same for every PyTorch model you'll ever train.
    """
    torch.manual_seed(seed)
    optimizer = torch.optim.Adam(model.parameters(), lr=lr)
    loss_fn = nn.CrossEntropyLoss()
    history = []
    model.train()
    for _ in range(epochs):
        order = torch.randperm(len(X))
        total = 0.0
        for start in range(0, len(X), batch_size):
            idx = order[start:start + batch_size]
            optimizer.zero_grad()              # 1. clear old gradients (they accumulate!)
            loss = loss_fn(model(X[idx]), y[idx])  # 2. forward pass + loss
            loss.backward()                    # 3. autograd fills p.grad for every parameter
            optimizer.step()                   # 4. update parameters
            total += loss.item() * len(idx)    # 5. .item() so we don't keep the graph alive
        history.append(total / len(X))
    return history


@torch.no_grad()
def accuracy(model: nn.Module, X: torch.Tensor, y: torch.Tensor) -> float:
    """Fraction correct, with the model in eval mode and no gradient tracking."""
    model.eval()
    return float((model(X).argmax(dim=1) == y).float().mean())
