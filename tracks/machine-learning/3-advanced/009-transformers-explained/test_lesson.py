import numpy as np
import pytest
import torch
import torch.nn.functional as F


@pytest.fixture
def m(load):
    return load("attention")


def test_tokenize_roundtrip(m):
    text = "hello world"
    stoi = m.build_char_vocab(text)
    assert stoi == {" ": 0, "d": 1, "e": 2, "h": 3, "l": 4, "o": 5, "r": 6, "w": 7}
    ids = m.encode("hello", stoi)
    np.testing.assert_array_equal(ids, [3, 2, 4, 4, 5])
    assert m.decode(ids, stoi) == "hello"


def test_embed(m):
    table = np.arange(12.0).reshape(4, 3)  # vocab of 4, d = 3
    np.testing.assert_array_equal(m.embed(np.array([2, 0, 2]), table), [[6, 7, 8], [0, 1, 2], [6, 7, 8]])


def test_positional_encoding(m):
    pe = m.positional_encoding(50, 16)
    assert pe.shape == (50, 16)
    np.testing.assert_allclose(pe[0], [0, 1] * 8, atol=1e-12)  # sin(0) = 0, cos(0) = 1
    assert np.abs(pe).max() <= 1.0
    assert pe[1, 0] == pytest.approx(np.sin(1.0))
    assert pe[3, 2] == pytest.approx(np.sin(3 / 10000 ** (2 / 16)))
    assert len({tuple(np.round(row, 6)) for row in pe}) == 50  # every position gets a distinct vector


def test_softmax_is_stable(m):
    x = np.array([[1000.0, 1000.0, -np.inf], [1.0, 2.0, 3.0]])
    s = m.softmax(x)
    np.testing.assert_allclose(s[0], [0.5, 0.5, 0.0])
    np.testing.assert_allclose(s.sum(axis=-1), [1.0, 1.0])
    np.testing.assert_allclose(s[1], torch.softmax(torch.tensor([1.0, 2.0, 3.0], dtype=torch.float64), 0))


def test_causal_mask(m):
    np.testing.assert_array_equal(m.causal_mask(3), [[1, 0, 0], [1, 1, 0], [1, 1, 1]])


def test_attention_matches_pytorch(m):
    rng = np.random.default_rng(0)
    Q, K, V = rng.normal(size=(5, 8)), rng.normal(size=(7, 8)), rng.normal(size=(7, 4))
    out, w = m.scaled_dot_product_attention(Q, K, V)
    assert out.shape == (5, 4) and w.shape == (5, 7)
    np.testing.assert_allclose(w.sum(axis=-1), 1.0)
    expected = F.scaled_dot_product_attention(*(torch.tensor(a) for a in (Q, K, V)))
    np.testing.assert_allclose(out, expected.numpy(), atol=1e-10)

    Kc, Vc = K[:5], V[:5]
    out_c, w_c = m.scaled_dot_product_attention(Q, Kc, Vc, mask=m.causal_mask(5))
    assert np.all(w_c[np.triu_indices(5, k=1)] == 0)  # zero weight on the future
    expected_c = F.scaled_dot_product_attention(*(torch.tensor(a) for a in (Q, Kc, Vc)), is_causal=True)
    np.testing.assert_allclose(out_c, expected_c.numpy(), atol=1e-10)


def test_causal_self_attention_cannot_see_the_future(m):
    rng = np.random.default_rng(1)
    d = 8
    X = rng.normal(size=(6, d))
    Wq, Wk, Wv = (rng.normal(size=(d, d)) for _ in range(3))
    out = m.self_attention(X, Wq, Wk, Wv, causal=True)
    X_changed = X.copy()
    X_changed[4:] = rng.normal(size=(2, d))  # rewrite the last two tokens
    out_changed = m.self_attention(X_changed, Wq, Wk, Wv, causal=True)
    np.testing.assert_allclose(out[:4], out_changed[:4])  # earlier positions unaffected
    assert not np.allclose(out[4:], out_changed[4:])
    bidirectional = m.self_attention(X_changed, Wq, Wk, Wv, causal=False)
    assert not np.allclose(bidirectional[:4], m.self_attention(X, Wq, Wk, Wv, causal=False)[:4])


def test_attention_without_positions_ignores_order(m):
    """Attention is a weighted average over a SET: shuffle the input, the outputs just shuffle along."""
    rng = np.random.default_rng(2)
    d = 8
    X = rng.normal(size=(5, d))
    Wq, Wk, Wv = (rng.normal(size=(d, d)) for _ in range(3))
    perm = np.array([3, 0, 4, 1, 2])
    out = m.self_attention(X, Wq, Wk, Wv, causal=False)
    np.testing.assert_allclose(m.self_attention(X[perm], Wq, Wk, Wv, causal=False), out[perm])
    with_pos = X + m.positional_encoding(5, d)
    shuffled_with_pos = X[perm] + m.positional_encoding(5, d)
    out_pos = m.self_attention(with_pos, Wq, Wk, Wv, causal=False)
    assert not np.allclose(m.self_attention(shuffled_with_pos, Wq, Wk, Wv, causal=False), out_pos[perm])
