"""Lesson 007: tensors, autograd, nn.Module and the training loop, on a dataset a straight line can't solve."""

import numpy as np
import torch
from torch import nn


def derivative(f, x: float) -> float:
    """df/dx at x, computed by autograd (no formulas, no finite differences)."""
    # TODO: t = torch.tensor(x, dtype=torch.float64, requires_grad=True); call f(t).backward();
    # the answer is in t.grad.
    raise NotImplementedError


def to_tensors(X: np.ndarray, y: np.ndarray):
    """numpy -> torch: features as float32 (n, d), class labels as int64 (n,) (what CrossEntropyLoss expects)."""
    # TODO: torch.as_tensor(..., dtype=...)
    raise NotImplementedError


class MLP(nn.Module):
    """in_dim -> hidden -> ReLU -> hidden -> ReLU -> n_classes. Outputs raw scores (logits), not probabilities."""

    def __init__(self, in_dim: int, hidden: int, n_classes: int):
        super().__init__()
        # TODO: self.net = nn.Sequential(nn.Linear(...), nn.ReLU(), ...). No softmax at the end:
        # CrossEntropyLoss applies (a numerically stable) log-softmax itself.
        raise NotImplementedError

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # TODO
        raise NotImplementedError


def train(model: nn.Module, X: torch.Tensor, y: torch.Tensor, epochs: int = 200, lr: float = 0.01,
          batch_size: int = 64, seed: int = 0) -> list[float]:
    """Mini-batch training with Adam and CrossEntropyLoss. Returns the mean training loss of each epoch.

    The five lines inside the loop are the same for every PyTorch model you'll ever train.
    """
    # TODO: torch.manual_seed(seed); optimizer = torch.optim.Adam(model.parameters(), lr=lr);
    # loss_fn = nn.CrossEntropyLoss(); model.train().
    # Each epoch: order = torch.randperm(len(X)); for each batch of indices:
    #   optimizer.zero_grad(); loss = loss_fn(model(X[idx]), y[idx]); loss.backward(); optimizer.step()
    # Accumulate loss.item() * len(idx) and append total / len(X) per epoch.
    raise NotImplementedError


@torch.no_grad()
def accuracy(model: nn.Module, X: torch.Tensor, y: torch.Tensor) -> float:
    """Fraction correct, with the model in eval mode and no gradient tracking."""
    # TODO: model.eval(); predicted class = logits.argmax(dim=1).
    raise NotImplementedError
