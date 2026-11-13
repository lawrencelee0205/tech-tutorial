# 006 · Embeddings

> Track: `ai-engineering` · Level: intermediate · Time: ~25 min

## Why it matters (2 min)
Models only know what's in their training data and your prompt. To answer questions about *your* docs, tickets or code, you have to find the few relevant passages out of millions, quickly. Embeddings turn text into vectors so "find similar text" becomes "find nearby vectors". The hard part is a set of design choices: how to chunk, which model, how many results, how to measure whether search works. Those are yours to make.

## Core concepts (8–10 min)

**An embedding** is a fixed-length list of numbers (e.g. 1024 floats) produced by an embedding model. Texts with similar *meaning* end up close together, so "forgot my login" lands near "reset your password" even with no shared words.

**Similarity.** Use **cosine similarity**: the angle between two vectors, from -1 to 1. If vectors are normalised to length 1 (most providers do this), cosine is just the dot product, which is why vector DBs are fast.

```
cosine(a, b) = dot(a, b) / (|a| · |b|)
```

**Search = embed the query, rank the stored vectors, take the top k.** A full scan like this exercise's `top_k` is fine for ~100k vectors. Beyond that, vector databases use approximate nearest-neighbour indexes (HNSW, IVF) that trade a little recall for a lot of speed. Postgres with **pgvector** is often enough. It's covered in the databases track.

**Where embeddings come from.** Anthropic doesn't offer an embeddings endpoint. Its docs point to providers such as **Voyage AI**. Practical rules:

| Rule | Why |
|---|---|
| Embed queries and documents with the **same model** (and its query/document `input_type`) | Vectors from different models live in different spaces; comparing them is meaningless |
| Store the model name and version with every vector | Changing model means re-embedding everything; plan for it like a migration |
| Use a **stable** hash or ID scheme | Python's `hash()` of a string changes every process, which breaks anything persisted |

**Chunking.** You embed *passages*, not whole documents: a 40-page PDF as one vector averages away every detail. Typical chunks are 200–800 tokens with 10–20% overlap so a sentence cut at a boundary still appears whole in one chunk.

| Chunks too small | Chunks too big |
|---|---|
| Lose context ("it" refers to what?) | Diluted vectors, poor ranking |
| More vectors to store and search | Fewer chunks fit in the prompt |

There's no universally right size. Pick one, then measure retrieval quality on real questions (lesson 008).

**This lesson's toy embedding** hashes words into buckets (a *lexical* bag-of-words). It runs offline and is deterministic, but it can't match synonyms: a test proves "car" and "automobile" score 0. That gap is exactly what a real embedding model fills. Production systems often combine both (**hybrid search**: keyword/BM25 + vectors), because exact matches on IDs, error codes and names still matter.

## Hands-on (10–15 min)
Implement the TODOs in `exercise/embed.py`:

1. `normalize` and `hash_embed`: the toy embedding (unit length, deterministic).
2. `cosine`: including the dimension-mismatch guard.
3. `top_k`: rank, best first, ties by index.
4. `chunk_words`: fixed-size chunks with overlap.

```bash
cd tracks/ai-engineering
uv run pytest 2-intermediate/006-embeddings
```

**Try it (offline):** `uv run python 2-intermediate/006-embeddings/exercise/embed.py` and look at what the lexical embedding gets wrong.

## Check yourself
1. You upgrade to a newer embedding model for new documents only. Search quality collapses. Why?
2. Why might you keep a keyword index next to the vector index?
3. Retrieval misses answers that sit across two paragraphs. Which knob would you try first, and how would you know it helped?

<details>
<summary>Answers</summary>

1. Old vectors and new query vectors come from different models, so their geometry isn't comparable. Re-embed the whole corpus (often into a new index, then switch over), and store the model version with each vector.
2. Embeddings blur exact tokens. Queries for an order ID, error code or function name often need exact matching. Hybrid search covers both.
3. Chunk size or overlap (bigger chunks, more overlap). To know whether it helped, run a labelled set of questions with known source passages before and after, and compare recall@k (lesson 008).

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (what an embedding is, cosine similarity, top-k and ANN search, embedding providers, chunking, hybrid search), each with a drill
- [Embeddings (Claude docs)](https://platform.claude.com/docs/en/build-with-claude/embeddings)
- [pgvector](https://github.com/pgvector/pgvector)

## Next
→ [007 · RAG pipeline](../007-rag-pipeline/)
