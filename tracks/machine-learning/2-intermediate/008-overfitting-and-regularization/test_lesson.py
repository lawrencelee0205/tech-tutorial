import numpy as np
import pytest
import torch
from torch import nn

torch.set_num_threads(1)  # tiny tensors: thread overhead costs more than it saves


@pytest.fixture
def m(load):
    return load("regularization")


@pytest.fixture
def wiggly():
    """y = sin(3x) + noise. Only 20 training points: easy to memorise, hard to generalise from."""
    rng = np.random.default_rng(0)

    def sample(n):
        x = rng.uniform(-1, 1, n)
        return x, np.sin(3 * x) + rng.normal(scale=0.3, size=n)

    return sample(20), sample(200)


def test_polynomial_features(m):
    np.testing.assert_array_equal(m.polynomial_features(np.array([2.0, 3.0]), 3), [[2, 4, 8], [3, 9, 27]])


def test_ridge_matches_least_squares_and_shrinks(m, wiggly):
    (x, y), _ = wiggly
    X = m.polynomial_features(x, 5)
    w0, b0 = m.ridge_fit(X, y, alpha=0.0)
    ref = np.linalg.lstsq(np.column_stack([X, np.ones(len(X))]), y, rcond=None)[0]
    np.testing.assert_allclose(np.append(w0, b0), ref, atol=1e-6)  # alpha=0 is plain least squares
    norms = [np.linalg.norm(m.ridge_fit(X, y, a)[0]) for a in [0.0, 0.01, 1.0, 100.0]]
    assert all(a > b for a, b in zip(norms, norms[1:]))  # stronger penalty, smaller weights


def test_validation_curve_is_u_shaped(m, wiggly):
    (x_tr, y_tr), (x_val, y_val) = wiggly
    X_tr, X_val = m.polynomial_features(x_tr, 12), m.polynomial_features(x_val, 12)
    alphas = np.logspace(-8, 2, 11)
    train_err, val_err = m.validation_curve(X_tr, y_tr, X_val, y_val, alphas)
    assert all(a <= b + 1e-12 for a, b in zip(train_err, train_err[1:]))  # train error only goes up
    best = int(np.argmin(val_err))
    assert 0 < best < len(alphas) - 1  # too little and too much regularization both lose
    assert val_err[0] > 1.5 * val_err[best]  # the unregularised model overfits
    assert val_err[0] > 5 * train_err[0]  # ...and the gap between train and val shows it


def test_dropout_only_in_training(m):
    torch.manual_seed(0)
    model = m.make_mlp(4, 64, 1, dropout=0.5)
    assert sum(isinstance(layer, nn.Dropout) for layer in model) == 2
    x = torch.ones(8, 4)
    model.train()
    assert not torch.equal(model(x), model(x))  # random neurons switched off on each call
    model.eval()
    assert torch.equal(model(x), model(x))  # deterministic at prediction time


def test_early_stopping_restores_best_weights(m, wiggly):
    (x_tr, y_tr), (x_val, y_val) = wiggly

    def t(a):
        return torch.tensor(a[:, None], dtype=torch.float32)

    torch.manual_seed(0)
    model = m.make_mlp(1, 128, 1)  # far more capacity than 20 points need
    history, best_epoch = m.train_with_early_stopping(
        model, t(x_tr), t(y_tr), t(x_val), t(y_val), max_epochs=2000, patience=100, lr=0.01
    )
    n_run = len(history["val"])
    assert n_run == len(history["train"])
    assert n_run < 2000, "should stop long before max_epochs"
    assert best_epoch == int(np.argmin(history["val"]))
    assert n_run == best_epoch + 101  # stopped exactly `patience` epochs after the best
    assert history["train"][-1] < history["train"][best_epoch]  # kept fitting train...
    assert history["val"][-1] > history["val"][best_epoch]  # ...while validation got worse
    model.eval()
    with torch.no_grad():
        restored = nn.functional.mse_loss(model(t(x_val)), t(y_val)).item()
    assert restored == pytest.approx(min(history["val"]), rel=1e-5)
