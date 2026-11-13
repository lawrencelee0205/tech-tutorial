# 012 · pgvector and vector search

> Track: `databases` · Level: advanced · Time: ~30 min

## Why it matters (2 min)
Semantic search, recommendations and RAG all come down to "find the rows whose embedding is nearest to this one". With pgvector that's a column type and an index in the Postgres you already run, next to your real data, with transactions and joins, instead of a separate vector database to keep in sync. You still have to choose the distance metric, the index, and the trade-off between recall and speed, and a wrong choice gives results that look fine and are quietly worse.

## Core concepts (8–10 min)

**Vectors and distances.** `vector(n)` stores `n` floats. Three operators, all "smaller = closer":

| Operator | Distance | Index opclass | Use when |
|---|---|---|---|
| `<->` | Euclidean (L2) | `vector_l2_ops` | magnitude matters (e.g. some image/geo features) |
| `<=>` | cosine (1 − cos θ, direction only) | `vector_cosine_ops` | most text embeddings |
| `<#>` | *negative* inner product | `vector_ip_ops` | normalized vectors (same ranking as cosine, cheaper) |

Use the metric your embedding model was trained with. With these hand-made `[animal, vehicle, food]` vectors, query `[1,0,0]`:

```
cosine (<=>):  Lion [10,0,0]  0.000   Wolf [8,1,0]  0.008   Kitten [0.9,0,0.3]  0.051
L2     (<->):  Kitten 0.32            Horse cart 0.76       Bicycle 1.13       ...  Lion 9.0
```

L2 says the closest thing to "pure animal" is a bicycle before a lion, because the lion's vector is long. Cosine compares direction only.

**Exact vs approximate.** `ORDER BY embedding <=> $1 LIMIT 10` without an index compares against every row: exact, and fine up to maybe 100k rows. ANN indexes trade a bit of **recall** (the share of the true top-k you get back) for speed:

| | HNSW | IVFFlat |
|---|---|---|
| How | multi-layer graph, greedy walk towards the query | k-means clusters; search the `probes` nearest clusters |
| Build | slower, more memory; fine on an empty table | fast; build **after** loading data (clusters come from it) |
| Query knob | `SET hnsw.ef_search = 100` (default 40) | `SET ivfflat.probes = 10` (default 1) |
| Default choice | yes | when build time or memory matters most |

```sql
CREATE INDEX ON items USING hnsw (embedding vector_cosine_ops);
```

The index is only used for `ORDER BY <distance operator> ... LIMIT k`, and only if its opclass matches the operator.

**The filtering trap.** `WHERE category = 'shoes' ORDER BY embedding <=> $1 LIMIT 10` with an HNSW index finds the ~40 nearest neighbours first, *then* filters, so it may return 3 rows, or none. Options: pgvector 0.8+ iterative scans (`SET hnsw.iterative_scan = relaxed_order`), a partial index per common filter, or partitioning by the filter column.

## Hands-on (10–15 min)
`setup.sql` creates `documents(id, title, embedding vector(3))` (8 hand-made rows) and `items(id, embedding vector(8))` (30k random rows). In `exercise/vectors.sql`:

- `nearest_documents(p_query vector, p_k integer) RETURNS TABLE (id integer, title text, distance double precision)`: the `p_k` nearest documents by **cosine** distance, closest first
- an HNSW (or IVFFlat) index on `items(embedding)` that serves `ORDER BY embedding <=> ... LIMIT k`

This lesson needs the `pgvector/pgvector:pg17` image. If you set up the track before this image was the default, run `docker compose up -d` once more (your data is kept).

```bash
cd tracks/databases
./check.sh 3-advanced/012-pgvector-and-vector-search
```

Done = `PASS`. Then compare the plans and timings with and without the index, and the effect of `ef_search`:

```bash
docker compose exec db psql -U learn -d learn -c "SET search_path TO lesson, public; EXPLAIN ANALYZE SELECT id FROM items ORDER BY embedding <=> '[0.5,0.5,0.5,0.5,0.5,0.5,0.5,0.5]' LIMIT 10;"
```

## Check yourself
1. Your model outputs normalized (length 1) vectors. Does it matter whether you use `<->`, `<=>` or `<#>`?
2. You built an index `USING hnsw (embedding vector_l2_ops)` but query with `<=>`. What happens?
3. How would you measure whether your HNSW index's recall is good enough?

<details>
<summary>Answers</summary>

1. Not for ranking: for unit vectors all three give the same order (L2² = 2 − 2·cos). `<#>` is the cheapest to compute. Make sure the vectors really are normalized, and keep the index opclass matched to the operator you query with.
2. The index is ignored for that query: Postgres falls back to computing the distance for every row and sorting (correct, but slow). Index opclass and query operator must match.
3. Take a sample of real queries, compute the exact top-k without the index (`SET enable_indexscan = off`, or a separate unindexed copy), and compare with the index's top-k: recall@k = overlap / k. Tune `ef_search` (or `m`/`ef_construction` at build time) until recall and latency are both acceptable.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (vectors and distance metrics, exact search and recall, HNSW indexes, IVFFlat indexes, filtered vector search), each with a drill
- [pgvector README (indexes, filtering, iterative scans)](https://github.com/pgvector/pgvector)
- [HNSW paper (Malkov & Yashunin)](https://arxiv.org/abs/1603.09320)

## Next
That's the end of the databases track. Go back to the [track overview](../../README.md) or pick a lesson to redo with your own data.
