"""Lesson 006: embeddings from first principles: vectors, cosine similarity, top-k search and chunking.

The embedding here is a toy (feature hashing over words) so everything runs offline and is
deterministic. Production systems call an embedding model instead (e.g. Voyage AI), but the
code around it (normalise, compare, rank, chunk) is the same.
"""

import hashlib
import math
import re

WORD = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    """Lowercase the text and return its alphanumeric words."""
    return WORD.findall(text.lower())


def normalize(vec: list[float]) -> list[float]:
    """Scale vec to length 1 (L2 norm). Return the zero vector unchanged."""
    # TODO: divide every element by sqrt(sum of squares). Guard against norm == 0.
    raise NotImplementedError


def bucket(token: str, dim: int) -> int:
    """Map a token to a bucket in [0, dim).

    Uses md5, not Python's hash(): hash() of a str is randomised per process, so
    vectors stored yesterday would not match queries embedded today.
    """
    return int.from_bytes(hashlib.md5(token.encode("utf-8")).digest()[:8], "big") % dim


def hash_embed(text: str, dim: int = 256) -> list[float]:
    """A toy embedding: count each token in its bucket, then normalise to unit length."""
    # TODO: start from [0.0] * dim, add 1.0 at bucket(token, dim) for every
    # token from tokenize(text), then return normalize(vec).
    raise NotImplementedError


def cosine(a: list[float], b: list[float]) -> float:
    """Cosine similarity: dot(a, b) / (|a| * |b|). 0.0 if either is a zero vector.

    Raise ValueError if the vectors have different lengths (mixing embedding models is a bug).
    """
    # TODO
    raise NotImplementedError


def top_k(query: list[float], vectors: list[list[float]], k: int) -> list[tuple[int, float]]:
    """Return the k most similar vectors as (index, score), best first. Break ties by lower index."""
    # TODO: score every vector with cosine, sort by (-score, index), take k.
    raise NotImplementedError


def chunk_words(text: str, size: int, overlap: int) -> list[str]:
    """Split text into chunks of `size` words, each sharing `overlap` words with the previous one.

    Raise ValueError unless 0 <= overlap < size. Return [] for text with no words.
    The last chunk may be shorter; stop as soon as a chunk reaches the end of the text.
    """
    # TODO: words = text.split(); step forward by (size - overlap) words each time,
    # joining words[start:start + size] with spaces. Break once start + size >= len(words).
    raise NotImplementedError


if __name__ == "__main__":
    docs = [
        "To reset your password, open Settings and choose Security.",
        "Invoices are emailed on the first day of each month.",
        "Our API rate limit is 100 requests per minute per key.",
        "You can change the email address on your account in Settings.",
    ]
    vectors = [hash_embed(d) for d in docs]
    for query in ["how do I reset my password", "how many requests per minute", "forgot my login"]:
        best = top_k(hash_embed(query), vectors, 1)[0]
        print(f"{query!r:35} -> {best[1]:.2f} {docs[best[0]]}")
    print("Note 'forgot my login': no shared words, so a lexical embedding can't find the password doc.")
