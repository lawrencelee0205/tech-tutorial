"""Lesson 009: the inside of a transformer layer, in numpy: tokens -> embeddings + positions -> attention."""

import numpy as np


# --- Tokens and embeddings -------------------------------------------------------------------

def build_char_vocab(text: str) -> dict[str, int]:
    """Character-level tokenizer: each distinct character gets an id, in sorted order."""
    return {ch: i for i, ch in enumerate(sorted(set(text)))}


def encode(text: str, stoi: dict[str, int]) -> np.ndarray:
    """"hi" -> array of token ids."""
    return np.array([stoi[ch] for ch in text], dtype=int)


def decode(ids: np.ndarray, stoi: dict[str, int]) -> str:
    """Inverse of encode."""
    itos = {i: ch for ch, i in stoi.items()}
    return "".join(itos[int(i)] for i in ids)


def embed(ids: np.ndarray, table: np.ndarray) -> np.ndarray:
    """Look up one learned vector per token: ids (T,), table (vocab, d) -> (T, d). It's just indexing."""
    return table[ids]


def positional_encoding(T: int, d: int) -> np.ndarray:
    """Sinusoidal positions from "Attention Is All You Need", shape (T, d), d even.

    PE[pos, 2i]   = sin(pos / 10000^(2i/d))
    PE[pos, 2i+1] = cos(pos / 10000^(2i/d))
    """
    pos = np.arange(T)[:, None]  # (T, 1)
    freq = 1.0 / 10000 ** (np.arange(0, d, 2) / d)  # (d/2,)
    pe = np.zeros((T, d))
    pe[:, 0::2] = np.sin(pos * freq)
    pe[:, 1::2] = np.cos(pos * freq)
    return pe


# --- Attention -------------------------------------------------------------------------------

def softmax(x: np.ndarray, axis: int = -1) -> np.ndarray:
    """Numerically stable: subtract the max first. -inf entries get weight exactly 0."""
    shifted = x - x.max(axis=axis, keepdims=True)
    e = np.exp(shifted)
    return e / e.sum(axis=axis, keepdims=True)


def causal_mask(T: int) -> np.ndarray:
    """(T, T) boolean, True where query i may look at key j, i.e. j <= i (no peeking at the future)."""
    return np.tril(np.ones((T, T), dtype=bool))


def scaled_dot_product_attention(Q: np.ndarray, K: np.ndarray, V: np.ndarray, mask: np.ndarray | None = None):
    """softmax(Q Kᵀ / sqrt(d_k)) V.  Q: (T, d_k), K: (S, d_k), V: (S, d_v).

    mask: optional (T, S) boolean, True = allowed. Disallowed scores become -inf before the softmax.
    Returns (output (T, d_v), weights (T, S)).
    """
    scores = Q @ K.T / np.sqrt(K.shape[-1])
    if mask is not None:
        scores = np.where(mask, scores, -np.inf)
    weights = softmax(scores, axis=-1)
    return weights @ V, weights


def self_attention(X: np.ndarray, Wq: np.ndarray, Wk: np.ndarray, Wv: np.ndarray, causal: bool = True) -> np.ndarray:
    """One attention head over a sequence X (T, d_model): project to Q, K, V, then attend."""
    mask = causal_mask(len(X)) if causal else None
    out, _ = scaled_dot_product_attention(X @ Wq, X @ Wk, X @ Wv, mask)
    return out
