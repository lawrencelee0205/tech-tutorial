import numpy as np
import pytest
import torch
from sklearn.datasets import make_moons
from sklearn.linear_model import LogisticRegression
from torch import nn

torch.set_num_threads(1)  # tiny tensors: thread overhead costs more than it saves


@pytest.fixture
def m(load):
    return load("nn")


@pytest.fixture
def moons():
    """Two interleaving half-circles: no straight line separates them."""
    X, y = make_moons(n_samples=600, noise=0.15, random_state=0)
    return X[:400], y[:400], X[400:], y[400:]


def test_autograd_derivative(m):
    assert m.derivative(lambda x: x**3 + 2 * x, 2.0) == pytest.approx(14.0)  # 3x² + 2
    assert m.derivative(torch.sin, 0.0) == pytest.approx(1.0)


def test_to_tensors(m):
    X, y = m.to_tensors(np.zeros((3, 2)), np.array([0, 1, 1]))
    assert X.dtype == torch.float32 and X.shape == (3, 2)
    assert y.dtype == torch.int64 and y.shape == (3,)


def test_mlp_shapes(m):
    torch.manual_seed(0)
    model = m.MLP(in_dim=2, hidden=16, n_classes=3)
    assert isinstance(model, nn.Module)
    assert model(torch.zeros(5, 2)).shape == (5, 3)
    n_params = sum(p.numel() for p in model.parameters())
    assert n_params == (2 * 16 + 16) + (16 * 16 + 16) + (16 * 3 + 3)


def test_mlp_beats_a_straight_line(m, moons):
    X_tr, y_tr, X_te, y_te = moons
    linear_acc = LogisticRegression().fit(X_tr, y_tr).score(X_te, y_te)

    torch.manual_seed(0)
    model = m.MLP(in_dim=2, hidden=32, n_classes=2)
    Xt, yt = m.to_tensors(X_tr, y_tr)
    losses = m.train(model, Xt, yt, epochs=60, lr=0.01, batch_size=100, seed=0)
    assert len(losses) == 60
    assert losses[-1] < losses[0] / 5
    acc = m.accuracy(model, *m.to_tensors(X_te, y_te))
    assert acc > 0.97
    assert acc > linear_acc + 0.05
