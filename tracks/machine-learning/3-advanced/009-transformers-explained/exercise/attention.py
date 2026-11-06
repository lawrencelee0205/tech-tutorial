"""Lesson 009: the inside of a transformer layer, in numpy: tokens -> embeddings + positions -> attention."""

import numpy as np


# --- Tokens and embeddings -------------------------------------------------------------------

def build_char_vocab(text: str) -> dict[str, int]:
    """Character-level tokenizer: each distinct character gets an id, in sorted order."""
    # TODO
    raise NotImplementedError


def encode(text: str, stoi: dict[str, int]) -> np.ndarray:
    """"hi" -> array of token ids."""
    # TODO
    raise NotImplementedError


def decode(ids: np.ndarray, stoi: dict[str, int]) -> str:
    """Inverse of encode."""
    # TODO: invert the dict (id -> char), then join.
    raise NotImplementedError


def embed(ids: np.ndarray, table: np.ndarray) -> np.ndarray:
    """Look up one learned vector per token: ids (T,), table (vocab, d) -> (T, d). It's just indexing."""
    # TODO: one line (compare lesson 001's one_hot).
    raise NotImplementedError


def positional_encoding(T: int, d: int) -> np.ndarray:
    """Sinusoidal positions from "Attention Is All You Need", shape (T, d), d even.

    PE[pos, 2i]   = sin(pos / 10000^(2i/d))
    PE[pos, 2i+1] = cos(pos / 10000^(2i/d))
    """
    # TODO: pos = np.arange(T)[:, None]; freq = 1 / 10000 ** (np.arange(0, d, 2) / d);
    # fill the even columns (pe[:, 0::2]) with sin(pos * freq) and the odd ones with cos.
    raise NotImplementedError


# --- Attention -------------------------------------------------------------------------------

def softmax(x: np.ndarray, axis: int = -1) -> np.ndarray:
    """Numerically stable: subtract the max first. -inf entries get weight exactly 0."""
    # TODO: x.max(axis=axis, keepdims=True); exp; divide by the sum (keepdims again).
    raise NotImplementedError


def causal_mask(T: int) -> np.ndarray:
    """(T, T) boolean, True where query i may look at key j, i.e. j <= i (no peeking at the future)."""
    # TODO: np.tril
    raise NotImplementedError


def scaled_dot_product_attention(Q: np.ndarray, K: np.ndarray, V: np.ndarray, mask: np.ndarray | None = None):
    """softmax(Q Kᵀ / sqrt(d_k)) V.  Q: (T, d_k), K: (S, d_k), V: (S, d_v).

    mask: optional (T, S) boolean, True = allowed. Disallowed scores become -inf before the softmax.
    Returns (output (T, d_v), weights (T, S)).
    """
    # TODO: scores = Q @ K.T / sqrt(d_k); np.where(mask, scores, -np.inf); softmax over keys (last axis).
    raise NotImplementedError


def self_attention(X: np.ndarray, Wq: np.ndarray, Wk: np.ndarray, Wv: np.ndarray, causal: bool = True) -> np.ndarray:
    """One attention head over a sequence X (T, d_model): project to Q, K, V, then attend."""
    # TODO: Q, K, V are X @ Wq, X @ Wk, X @ Wv; use causal_mask when causal; return only the output.
    raise NotImplementedError
