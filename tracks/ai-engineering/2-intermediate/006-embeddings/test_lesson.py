import math

import pytest

DOCS = [
    "To reset your password, open Settings and choose Security.",
    "Invoices are emailed on the first day of each month.",
    "Our API rate limit is 100 requests per minute per key.",
]


@pytest.fixture
def m(load):
    return load("embed")


def test_normalize(m):
    assert m.normalize([3.0, 4.0]) == pytest.approx([0.6, 0.8])
    assert m.normalize([0.0, 0.0]) == [0.0, 0.0]


def test_hash_embed_is_unit_length_and_deterministic(m):
    v = m.hash_embed("Reset your password", dim=64)
    assert len(v) == 64
    assert math.sqrt(sum(x * x for x in v)) == pytest.approx(1.0)
    assert v == m.hash_embed("reset YOUR password!", dim=64)


def test_hash_embed_empty_text(m):
    assert m.hash_embed("...", dim=8) == [0.0] * 8


def test_cosine_basics(m):
    assert m.cosine([1.0, 0.0], [2.0, 0.0]) == pytest.approx(1.0)
    assert m.cosine([1.0, 0.0], [0.0, 3.0]) == pytest.approx(0.0)
    assert m.cosine([1.0, 1.0], [-1.0, -1.0]) == pytest.approx(-1.0)
    assert m.cosine([0.0, 0.0], [1.0, 0.0]) == 0.0


def test_cosine_rejects_dimension_mismatch(m):
    with pytest.raises(ValueError):
        m.cosine([1.0, 0.0], [1.0, 0.0, 0.0])


def test_cosine_equals_dot_for_unit_vectors(m):
    a, b = m.hash_embed("rate limit per key"), m.hash_embed("requests per minute")
    assert m.cosine(a, b) == pytest.approx(sum(x * y for x, y in zip(a, b)))


def test_top_k_ranks_best_first(m):
    vectors = [m.hash_embed(d) for d in DOCS]
    results = m.top_k(m.hash_embed("what is the rate limit per minute"), vectors, 2)
    assert len(results) == 2
    assert results[0][0] == 2
    assert results[0][1] >= results[1][1]


def test_top_k_breaks_ties_by_index(m):
    assert [i for i, _ in m.top_k([1.0, 0.0], [[0.0, 1.0], [1.0, 0.0], [1.0, 0.0]], 2)] == [1, 2]


def test_lexical_embedding_misses_synonyms(m):
    # The limitation that real (semantic) embedding models fix.
    assert m.cosine(m.hash_embed("car"), m.hash_embed("automobile")) == 0.0


def test_chunk_words_with_overlap(m):
    text = " ".join(f"w{i}" for i in range(10))
    assert m.chunk_words(text, size=4, overlap=1) == ["w0 w1 w2 w3", "w3 w4 w5 w6", "w6 w7 w8 w9"]


def test_chunk_words_short_and_empty(m):
    assert m.chunk_words("a b", size=5, overlap=2) == ["a b"]
    assert m.chunk_words("   ", size=5, overlap=2) == []


def test_chunk_words_validates(m):
    with pytest.raises(ValueError):
        m.chunk_words("a b c", size=3, overlap=3)
