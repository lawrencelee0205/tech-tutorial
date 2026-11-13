# 006 · Deep dive: Embeddings

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/embed.py` plus a test you add to `test_lesson.py`. Check it with `uv run pytest 2-intermediate/006-embeddings` (run from `tracks/ai-engineering`). Everything runs offline; no API key or embedding provider needed.

Contents:
1. [What an embedding is](#1-what-an-embedding-is)
2. [Cosine similarity and normalisation](#2-cosine-similarity-and-normalisation)
3. [Search: exact top-k and approximate indexes](#3-search-exact-top-k-and-approximate-indexes)
4. [Where embeddings come from](#4-where-embeddings-come-from)
5. [Chunking](#5-chunking)
6. [Lexical, semantic and hybrid search](#6-lexical-semantic-and-hybrid-search)

---

## 1. What an embedding is

### A function from text to a point
An embedding model maps a piece of text to a fixed-length vector. Training pushes texts that mean similar things toward nearby points and unrelated texts apart. Nobody designs what each dimension means; only distances and angles between vectors are meaningful, and only between vectors from the same model.

### The toy model in this lesson
`hash_embed` is **feature hashing**: each word is mapped to one of `dim` buckets by a stable hash, the bucket counts form the vector, and the result is normalised. It's a bag of words:

| Property | `hash_embed` | A trained embedding model |
|---|---|---|
| Deterministic | yes | yes, for a fixed model version |
| Synonyms ("car" / "automobile") | no overlap, score 0 | close |
| Word order | ignored | used |
| Exact tokens (IDs, error codes) | matched exactly | often blurred |
| Cost | free, local | an API call or a GPU per text |

### Collisions
With `dim` buckets and many distinct words, different words share buckets. That adds noise: two unrelated texts can score above zero because their words happened to collide. More dimensions mean fewer collisions and more memory. Real embedding models have the same memory trade-off (dimension × 4 bytes per `float32` vector, times the number of chunks), without the collision problem.

### Back-of-envelope storage
1M chunks × 1024 dimensions × 4 bytes ≈ 4 GB of raw vectors, before index overhead. That number decides whether "just keep it in Postgres" is easy or needs planning.

**Drill:** add a keyword argument `ngrams: int = 1` to `hash_embed`. With `ngrams=2`, add a bucket count for each adjacent word pair (for example the token `"reset password"`) on top of the single words. Test that with the default, `"reset password"` and `"password reset"` have cosine 1.0, and with `ngrams=2` the cosine is strictly below 1.0. This shows how a lexical model can capture a bit of word order.

---

## 2. Cosine similarity and normalisation

### Why cosine
Cosine compares direction and ignores length. In the toy model, length grows with text length, so a long document and a short query about the same thing point the same way but have very different lengths. Cosine ignores that difference; Euclidean distance doesn't.

### Unit vectors make it cheap
If every vector has length 1, then `cosine(a, b) == dot(a, b)`, and the Euclidean distance becomes a simple function of cosine:

```
|a − b|² = 2 − 2·cos(a, b)        (for unit vectors)
```

So for unit vectors, ranking by cosine, by dot product, or by smallest Euclidean distance all give the same order. That's why vector databases ask you to pick a metric, and why normalising once at write time saves work on every query.

### Numeric details

| Detail | Why it matters |
|---|---|
| Zero vector | Has no direction; `cosine` returns 0.0 instead of dividing by zero |
| Dimension mismatch | Always a bug (two models mixed, or a truncated vector); `cosine` raises |
| Floating point | Scores of identical texts can come out as `0.9999999999999998`. Compare with a tolerance (`pytest.approx`) |
| `float32` vs `float64` | Stores use `float32` to halve memory; precision is plenty for ranking |
| Negative scores | Possible with real models; don't assume scores are in `[0, 1]` |

### Scores aren't probabilities
A cosine of 0.82 doesn't mean "82% relevant". Score ranges vary by model and by corpus. A fixed threshold ("ignore anything under 0.7") has to be tuned on your data and re-tuned when you change models.

**Drill:** add a keyword argument `assume_normalized: bool = False` to `top_k`. When it's `True`, score with a plain dot product instead of `cosine`. Add a test that builds vectors with `hash_embed` from the test file's `DOCS`, and checks that `top_k(q, vectors, 3)` and `top_k(q, vectors, 3, assume_normalized=True)` return the same indices and `pytest.approx`-equal scores.

---

## 3. Search: exact top-k and approximate indexes

### Exact search
`top_k` scores every vector and sorts: `O(n·d)` to score, `O(n log n)` to sort. Two easy improvements:

- Use `heapq.nlargest(k, ...)`, which keeps only the best `k` while scanning: `O(n log k)`. Careful with ties: `top_k` must order equal scores by lower index, so give the heap a key that encodes that, such as `(score, -index)`.
- Vectorise the scoring with NumPy (one matrix-vector product). On a laptop this handles hundreds of thousands of vectors per query quickly. NumPy isn't installed in this track, so that's for your own experiments.

### Approximate nearest neighbour (ANN)
Past a few hundred thousand vectors, or at high query rates, exact search gets too slow. ANN indexes trade a little **recall** (sometimes missing a true top-k item) for a lot of speed:

| Index | Idea | Trade-offs |
|---|---|---|
| HNSW | A layered graph; search walks from coarse to fine neighbours | Fast and accurate; uses a lot of memory; slower to build |
| IVF (inverted file) | Cluster the vectors; search only the nearest clusters | Less memory; needs training on representative data; recall depends on how many clusters you probe |

Both have a knob that trades speed for recall at query time (`ef_search` for HNSW, the number of probes for IVF). Measure recall against exact search on a sample before you tune it.

### pgvector in one screen
Postgres with the `pgvector` extension is often enough, and it keeps vectors next to the rows they describe:

```sql
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE chunks (
    id         bigserial PRIMARY KEY,
    doc_id     text NOT NULL,
    body       text NOT NULL,
    model      text NOT NULL,          -- which embedding model produced the vector
    embedding  vector(1024) NOT NULL
);

CREATE INDEX ON chunks USING hnsw (embedding vector_cosine_ops);

-- $1 is the query vector, $2 the model name. <=> is cosine distance (1 - cosine similarity).
SELECT id, body, 1 - (embedding <=> $1) AS score
FROM chunks
WHERE model = $2
ORDER BY embedding <=> $1
LIMIT 5;
```

pgvector's operators: `<->` is Euclidean distance, `<#>` is the *negative* inner product, `<=>` is cosine distance. Use the one that matches the index's operator class, or the index isn't used.

### Gotcha: filters and ANN
With an ANN index, the `WHERE` clause is applied to candidates the index returns, so a selective filter (one tenant out of thousands) can leave you with fewer than `k` rows. Options: partition or index per tenant, raise the search breadth, or use your store's filtered-search features (recent pgvector versions add iterative index scans for this). Test with your real filter selectivity.

**Drill:** add a keyword argument `min_score: float | None = None` to `top_k` that drops results scoring below it, and re-implement the ranking with `heapq.nlargest` and a key that keeps the "ties by lower index" rule. Keep `test_top_k_breaks_ties_by_index` passing, and add a test that compares your heap version against a plain `sorted(...)` reference on 200 random vectors (use `random.Random(0)` for a fixed seed) for several values of `k`.

---

## 4. Where embeddings come from

### Providers
Anthropic doesn't offer an embeddings endpoint; its docs point to providers such as Voyage AI. Open-source models you run yourself are the other option. Whatever you pick, the code around it (normalise, store, compare, rank, chunk) is what this lesson builds.

### Rules that prevent painful bugs

| Rule | Failure if you break it |
|---|---|
| Embed queries and documents with the same model | Scores are meaningless, and nothing errors if the dimensions happen to match |
| Use the provider's query/document `input_type` if it has one | Slightly worse ranking, no error |
| Store model name and version with every vector | You can't tell which vectors need re-embedding after an upgrade |
| Use a stable ID and hash scheme | Python's `hash()` of a `str` is randomised per process (unless `PYTHONHASHSEED` is fixed), so anything persisted with it stops matching after a restart |
| Batch your embedding calls | One call per chunk is slow and hits rate limits |

### Changing models is a migration
New model, new vector space. Treat it like a schema migration:

1. Create a new index (or a new column) for the new model.
2. Backfill: re-embed the whole corpus in batches.
3. Evaluate retrieval quality on your labelled questions, old vs new.
4. Switch queries over, keeping the old index for rollback.
5. Drop the old index later.

During the backfill, every new or updated document has to be embedded with both models.

### Caching
Embeddings are deterministic for a fixed model, so cache them by `(model, hash of the exact text)`. Re-indexing unchanged documents then costs nothing. This is where the stable hash from the table matters.

**Drill:** add a small `@dataclass` `Embedded` with fields `model: str` and `vector: list[float]`, and a function `search(query: Embedded, items: list[Embedded], k: int)` that raises `ValueError` if any item's `model` differs from the query's, then delegates to `top_k`. Test that mixing `"toy-v1"` and `"toy-v2"` raises even when the vectors have the same length (which `cosine`'s dimension check can't catch), and that same-model search returns the same result as `top_k`.

---

## 5. Chunking

### Why chunk at all
One vector per document averages everything in it. A 40-page manual becomes a point "somewhere near manuals in general", and a question about page 23 can't find it. Chunking gives each passage its own vector, and also gives you something small enough to put in the prompt (lesson 007).

### Strategies

| Strategy | How | Good for |
|---|---|---|
| Fixed size + overlap (`chunk_words`) | Every N words, sharing M with the previous chunk | Simple baseline, unstructured text |
| Structure-aware | Split on headings, paragraphs, list items, then merge or split to a size range | Docs, wikis, Markdown |
| Sentence-based | Group whole sentences up to a size | Prose where cutting mid-sentence hurts |
| Code-aware | Split on functions or classes | Source code |

Most production pipelines use structure-aware splitting with a size cap and some overlap.

### Practical details
- **Measure size in tokens of the embedding model**, not words, if the model has an input limit. Words are a proxy, as in lesson 002.
- **Store metadata with each chunk**: document ID, position (offset or page), heading path, last-modified time. You need it for citations, filtering, and re-indexing changed documents.
- **Prepend context.** Adding the document title or section heading to a chunk's text before embedding ("Billing > Refunds: ...") often helps a chunk that makes no sense on its own.
- **Overlap costs storage.** 20% overlap means about 20% more chunks to embed and store.

### Off-by-one traps in `chunk_words`
The step is `size - overlap`. If `overlap >= size` the loop never advances, which is why the function validates it. Stopping as soon as a chunk reaches the end avoids a final chunk that is entirely overlap.

**Drill:** write a property-style test for `chunk_words`. For every combination of word count `n` in `range(0, 30)`, `size` in `range(1, 8)` and `overlap` in `range(0, size)`: joining the chunks (removing the overlapping words from each chunk after the first) gives back the original word list; every chunk except the last has exactly `size` words; and consecutive chunks share exactly `overlap` words. This finds edge cases faster than hand-picked examples.

---

## 6. Lexical, semantic and hybrid search

### Two kinds of "similar"

| Query | Lexical (keyword, BM25) | Semantic (embeddings) |
|---|---|---|
| "forgot my login" vs "reset your password" | misses (no shared words) | finds |
| `ERR_4012`, `A-1042`, `get_order_status` | finds exactly | often misses or ranks low |
| Rare product names | finds | depends on the model |
| Typos | misses | often tolerant |

`test_lexical_embedding_misses_synonyms` pins the left column's weakness. Embedding models have the opposite weakness on exact identifiers.

### Hybrid search
Run both searches and merge the ranked lists. Scores from BM25 and cosine are on different scales, so don't add them. **Reciprocal rank fusion (RRF)** merges on rank instead:

```
score(doc) = Σ over each ranked list containing doc of 1 / (k + rank)
```

with `rank` starting at 1 and `k` a constant (60 is the usual default, from the original RRF paper by Cormack, Clarke and Büttcher, SIGIR 2009). Documents ranked high in either list rise; documents found by both rise most. No score calibration needed.

### Rerankers
A second stage often helps more than tuning the first: retrieve, say, 50 candidates cheaply (hybrid search), then reorder them with a slower, more accurate model that looks at query and passage together (a cross-encoder reranker), and keep the top 5. You trade latency for precision.

### Measure, don't guess
Every choice in this lesson (model, chunk size, overlap, hybrid weights, `k`) should be judged on a labelled set: questions with the chunk(s) that answer them. Report **recall@k** (did the right chunk appear in the top k?). That's lesson 008, and it's the only way to know whether a change helped.

**Drill:** add `rrf(rankings: list[list[int]], k: int = 60) -> list[int]` that takes several ranked lists of document indices (best first) and returns all indices ordered by fused score, best first, breaking ties by lower index. Test: `rrf([[0, 1, 2], [2, 1, 0]]) == [0, 2, 1]`. Check that by hand: `1/61 + 1/63` is slightly larger than `2/62`, so a document ranked first in one list and last in the other edges out one ranked second in both. Also test that a document appearing in only one list still shows up, and that an empty input gives `[]`. Then use it to combine `top_k` results from `hash_embed` with a second ranking of your choice.

---

## Further reading
- [Embeddings (Claude docs)](https://platform.claude.com/docs/en/build-with-claude/embeddings)
- [pgvector](https://github.com/pgvector/pgvector)
- [Malkov and Yashunin, HNSW paper](https://arxiv.org/abs/1603.09320)
- [Python `hash()` and `PYTHONHASHSEED`](https://docs.python.org/3/reference/datamodel.html#object.__hash__)

Back to [the lesson](README.md).
