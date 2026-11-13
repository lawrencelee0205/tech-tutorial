# 012 · Deep dive: pgvector and vector search

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small extension of `exercise/vectors.sql`. `./check.sh 3-advanced/012-pgvector-and-vector-search` must still print `PASS`, and most drills add a few assertions in a scratch file `drill.sql` that you run right after the check.

How to run a drill (from `tracks/databases`, Postgres 17 with pgvector as in the track README):

```bash
./check.sh 3-advanced/012-pgvector-and-vector-search \
  && docker compose exec -T db psql -U learn -d learn -v ON_ERROR_STOP=1 < drill.sql
```

`check.sh` leaves the `lesson` schema loaded, so start `drill.sql` with `SET search_path TO lesson, public;` (`public` in case the `vector` extension lives there). After the check, `documents` (8 rows) and `items` (30,000 rows, analyzed) exist with your function and index. Drill assertions use the same style as `check.sql`: a `DO` block that raises `FAIL: ...`. Keep `drill.sql` out of git.

Some features below depend on the pgvector version, not the Postgres version. See yours with:

```sql
SELECT extversion FROM pg_extension WHERE extname = 'vector';
```

Contents:
1. [Vectors and distance metrics](#1-vectors-and-distance-metrics)
2. [Exact search and recall](#2-exact-search-and-recall)
3. [HNSW indexes](#3-hnsw-indexes)
4. [IVFFlat indexes](#4-ivfflat-indexes)
5. [Filtered vector search](#5-filtered-vector-search)

---

## 1. Vectors and distance metrics

### The types
| Type | Stores | Max dimensions in an HNSW/IVFFlat index | Since |
|---|---|---|---|
| `vector(n)` | 4-byte floats, `4 × n + 8` bytes | 2,000 | always |
| `halfvec(n)` | 2-byte floats, `2 × n + 8` bytes | 4,000 | pgvector 0.7.0 |
| `sparsevec(n)` | only the non-zero elements | 1,000 non-zero elements (HNSW only) | pgvector 0.7.0 |
| `bit(n)` | binary vectors (Postgres's own type) | 64,000 | pgvector 0.7.0 |

A `vector(3)` column rejects a 4-element value. A function parameter declared plain `vector` (like `p_query` in the exercise) accepts any length, and comparing vectors of different lengths raises an error at query time.

For embeddings with more than 2,000 dimensions, the usual trick is to keep the `vector` column and index a `halfvec` expression (half the size, a small precision loss). The query must then use the same expression:

```sql
CREATE INDEX ON items USING hnsw ((embedding::halfvec(8)) halfvec_cosine_ops);
SELECT id FROM items ORDER BY embedding::halfvec(8) <=> '[...]' LIMIT 10;
```

### The operators
| Operator | Distance | Function |
|---|---|---|
| `<->` | Euclidean (L2) | `l2_distance(a, b)` |
| `<=>` | cosine distance, `1 − cos θ` (range 0 to 2) | `cosine_distance(a, b)` |
| `<#>` | **negative** inner product | `inner_product(a, b)` returns the positive one |
| `<+>` | L1 (taxicab), pgvector 0.7.0+ | `l1_distance(a, b)` |

`<#>` is negative because Postgres index scans can only return rows in ascending order of the operator's result. "Most similar" must be "smallest", so the inner product is flipped. Remember to flip it back (`(a <#> b) * -1`) when you show a similarity score.

### How the metrics relate
For unit-length vectors, `‖a − b‖² = 2 − 2·cos θ`, and the inner product equals `cos θ`. All three operators then rank rows the same way. That's why many embedding models normalize their output, and why `<#>` (the cheapest to compute) is a common choice for them. Check rather than assume: `vector_norm(embedding)` should be 1 for every row. `l2_normalize(v)` (pgvector 0.7.0+) normalizes a vector.

For vectors that aren't normalized, the metrics really differ:
- **L2** treats length as meaning. The lesson's Kitten `[0.9, 0, 0.3]` is closer to `[1, 0, 0]` than the Lion `[10, 0, 0]` is.
- **Cosine** ignores length entirely.
- **Inner product** rewards length: long vectors score high against almost everything.

Use the metric the embedding model was trained with; its documentation says which.

### Gotchas
- The cosine of a zero vector is undefined; pgvector returns NaN for it. Reject all-zero embeddings (a failed embedding call often produces one) with a `CHECK` constraint such as `CHECK (vector_norm(embedding) > 0)`.
- Every embedding in a column must come from the **same model** (and model version). Distances between vectors from two models are meaningless, even with the same number of dimensions. Store the model name next to the vector, and re-embed everything when you switch.

**Drill:** add `nearest_documents_unit(p_query vector, p_k integer)` to `exercise/vectors.sql`, with the same `RETURNS TABLE` as `nearest_documents`, but ordering by **L2** distance between `l2_normalize(d.embedding)` and `l2_normalize(p_query)`. In `drill.sql`, assert that `string_agg(title, ',' ORDER BY distance)` over `nearest_documents_unit('[1,0,0]', 3)` is `'Lion,Wolf,Kitten'`, the same as the cosine version, while plain `<->` on the raw vectors gives `Kitten` first. Then check the identity: for every row of `documents` and the query `'[0.3,0.5,0.8]'`, raise `FAIL` if `abs((l2_normalize(embedding) <-> l2_normalize(q)) ^ 2 - 2 * (embedding <=> q))` is above `1e-4`.

---

## 2. Exact search and recall

### Exact search is a sort
Without a usable index, `ORDER BY embedding <=> $1 LIMIT 10` computes the distance to every row and keeps the best 10 with a top-N heapsort. Cost grows with rows × dimensions. It's exact, simple, and often fast enough:
- up to roughly 100k vectors of a few hundred dimensions;
- whenever another condition already narrows the rows a lot. "This user's 2,000 notes" needs a B-tree on `user_id`, not an ANN index.

Parallel sequential scans help exact search on larger tables.

### Recall
An approximate index can miss some of the true nearest neighbours. **Recall@k** is the share of the exact top-k that the index returned:

```
recall@10 = |approximate top 10 ∩ exact top 10| / 10
```

Recall measures fidelity to exact search, not answer quality. A recall of 0.95 with a poor embedding model still gives poor answers, and a perfect search can't fix that. But a drop in recall is something only you will notice: the results still look plausible.

### Measuring it
1. Take a sample of real query vectors (a few hundred, from logs).
2. For each, compute the exact top-k by turning off index scans for that transaction: `SET LOCAL enable_indexscan = off;` (HNSW and IVFFlat don't support bitmap scans, so the planner falls back to a sequential scan).
3. Compute the approximate top-k with the index, and average the overlap.
4. Track it when the data grows or the index settings change. Recall at 1M rows can be lower than at 10k with the same settings.

Inside a function, `set_config('enable_indexscan', 'off', true)` is the same as `SET LOCAL`, and dynamic SQL (`EXECUTE`) makes sure each query is planned with the settings in force at that moment.

**Drill:** add `recall_at_k(p_query vector, p_k integer) RETURNS numeric` to `exercise/vectors.sql` (`LANGUAGE plpgsql`). It runs `SELECT array_agg(id) FROM (SELECT id FROM items ORDER BY embedding <=> $1 LIMIT $2) s` twice with `EXECUTE ... INTO ... USING`: once with `enable_indexscan` off (exact), once with `enable_indexscan` on and `enable_seqscan` off (index), each set with `set_config(..., true)`. It returns the overlap divided by `p_k` (`cardinality(ARRAY(SELECT unnest(a) INTERSECT SELECT unnest(b)))`), and sets both settings back to `on` before returning. In `drill.sql`, call `setseed(0.5)`, then in a `DO` block average `recall_at_k` over 20 random query vectors (`(SELECT array_agg(random()::real) FROM generate_series(1, 8))::vector(8)`) with `k = 10`, three times: after `SET LOCAL hnsw.ef_search = 10`, `40` and `200`. `RAISE NOTICE` the three averages, and raise `FAIL` unless the one at 200 is at least 0.95.

---

## 3. HNSW indexes

### How it works
HNSW (Hierarchical Navigable Small World) builds a graph: each vector is linked to some of its near neighbours. Upper layers hold few nodes with long links; the bottom layer holds every node. A search starts at the top, greedily walks towards the query, drops a layer, and repeats. At the bottom, it keeps a candidate list of size `ef_search` and returns the best of them.

### The knobs
| Setting | Default | Set at | Effect |
|---|---|---|---|
| `m` | 16 | `CREATE INDEX ... WITH (m = 16)` | links per node per layer: higher = better recall, bigger index, slower build |
| `ef_construction` | 64 | `CREATE INDEX ... WITH (ef_construction = 64)` | candidate list while building: higher = better graph, slower build |
| `hnsw.ef_search` | 40 | `SET` / `SET LOCAL` | candidate list while searching: higher = better recall, slower queries |

Tune `ef_search` first: it's free to change per query (`SET LOCAL` inside the transaction), and you can measure the effect with section 2's recall. Rebuild with bigger `m` or `ef_construction` only if a large `ef_search` still doesn't reach the recall you need.

### ef_search caps the result count
Without iterative scans (section 5), an HNSW scan returns at most `ef_search` rows. `LIMIT 100` with the default `ef_search = 40` quietly returns 40 rows. Keep `ef_search` at least as large as your biggest `LIMIT`.

### Building and maintaining
- An HNSW index can be created on an empty table and kept up to date by inserts; nothing is trained from the data.
- Builds are much faster when the graph fits in `maintenance_work_mem`; pgvector prints a notice when it no longer does. Raise it for the build session only (`SET maintenance_work_mem = '2GB'`), within what the server's RAM allows.
- Parallel builds (pgvector 0.6.0+) use `max_parallel_maintenance_workers`.
- Inserts are much more expensive than into a B-tree: each one searches the graph to find its neighbours. Bulk-load first, then build the index.
- Deleted and updated rows leave entries that `VACUUM` has to remove while repairing the graph, which can be slow. pgvector's documentation suggests `REINDEX INDEX CONCURRENTLY` before vacuuming a heavily changed table.
- Like any index build on a live table, use `CREATE INDEX CONCURRENTLY` (lesson 007).

**Drill:** in `exercise/vectors.sql`, build your index `WITH (m = 24, ef_construction = 100)` and rerun the check. In `drill.sql`: (a) assert that the index's `pg_class.reloptions` contains `'m=24'` (find it through `pg_index` and `pg_am` with `amname = 'hnsw'`, as `check.sql` does); (b) in a `DO` block with `SET LOCAL enable_seqscan = off;` and `SET LOCAL hnsw.ef_search = 5;`, count the rows of `SELECT id FROM items ORDER BY embedding <=> '[0.5,0.5,0.5,0.5,0.5,0.5,0.5,0.5]' LIMIT 20` and raise `FAIL` unless it's fewer than 20; (c) in the same block, `SET LOCAL hnsw.iterative_scan = strict_order;` (pgvector 0.8.0+) and assert the same query now returns 20.

---

## 4. IVFFlat indexes

### How it works
IVFFlat runs k-means on the table's rows when the index is **built**, and splits the vectors into `lists` clusters. Each vector is stored in the list of its nearest cluster centre. A query compares itself with the centres, then searches only the `probes` nearest lists, exactly.

### The knobs
| Setting | Default | Guidance from the pgvector docs |
|---|---|---|
| `lists` (build) | 100 | `rows / 1000` up to 1M rows, `sqrt(rows)` above that |
| `ivfflat.probes` (query) | 1 | start at `sqrt(lists)`; higher = better recall, slower |

A true neighbour that sits just across a cluster border is missed unless its list is probed. That's why `probes = 1` often gives poor recall.

### Trade-offs against HNSW
| | HNSW | IVFFlat |
|---|---|---|
| Build time and memory | higher | lower |
| Index size | larger | smaller |
| Recall at the same speed | usually better | usually worse |
| Empty table | fine | don't: the centres come from the rows present at build time |
| Data drift | adapts as rows are inserted | centres go stale; rebuild (`REINDEX INDEX CONCURRENTLY`) |

IVFFlat makes sense when build time or memory is the constraint, for example rebuilding a large index often. Otherwise HNSW is the default choice.

### Gotcha: the index is only as good as its sample
If you build an IVFFlat index right after loading 1% of the data, the clusters describe that 1%. Everything inserted later lands in whichever list fits least badly, lists become unbalanced, and recall falls. Build after the bulk load, and rebuild when the data has changed a lot.

**Drill:** compare IVFFlat recall at two probe settings, without changing your exercise. In `drill.sql`, wrap it in `BEGIN; ... ROLLBACK;`: drop your HNSW index (by its name), `CREATE INDEX items_ivf_idx ON items USING ivfflat (embedding vector_cosine_ops) WITH (lists = 30);` (30,000 rows / 1000), then in a `DO` block use section 2's `recall_at_k` to average recall over 20 random queries after `SET LOCAL ivfflat.probes = 1`, and again after `SET LOCAL ivfflat.probes = 10`. `RAISE NOTICE` both, and raise `FAIL` unless the second is higher. `ROLLBACK` brings your HNSW index back. (If you skipped section 2's drill, compare the two `array_agg(id)` results for one query by hand instead.)

---

## 5. Filtered vector search

### The trap
```sql
SELECT id FROM items
WHERE category = 7
ORDER BY embedding <=> $1
LIMIT 10;
```

With an HNSW index, Postgres asks the index for the nearest rows and applies `category = 7` as a filter afterwards. The index only produces `ef_search` candidates (40 by default). If 2% of rows are in category 7, about one of those 40 matches, and the query returns 1 row instead of 10. No error, just fewer (and not necessarily the right) results.

### The options
| Option | How | Trade-off |
|---|---|---|
| Iterative scans (pgvector 0.8.0+) | `SET hnsw.iterative_scan = strict_order` or `relaxed_order` | keeps scanning until `LIMIT` is filled or `hnsw.max_scan_tuples` (default 20,000) is reached |
| Raise `ef_search` | `SET LOCAL hnsw.ef_search = 400` | simple; slower for every query; still no guarantee |
| Partial index per hot filter value | `CREATE INDEX ... USING hnsw (embedding vector_cosine_ops) WHERE (category = 7)` | exact fit; only for a few known values |
| Partition by the filter column | lesson 010; each partition gets its own vector index | good for tenants; pruning needs the filter in every query |
| Exact search on the filtered rows | a B-tree on `category`, no ANN | best when the filter is very selective (section 2) |

### Iterative scan modes
- `strict_order`: results come back exactly in distance order.
- `relaxed_order`: results may be slightly out of order, in exchange for better recall and speed. Re-sort them in an outer query; a `MATERIALIZED` CTE keeps the planner from merging the two levels:

```sql
WITH candidates AS MATERIALIZED (
    SELECT id, embedding <=> $1 AS distance
    FROM items
    WHERE category = 7
    ORDER BY distance
    LIMIT 10
)
SELECT * FROM candidates ORDER BY distance;
```

IVFFlat has `ivfflat.iterative_scan` too (`off` or `relaxed_order` only), bounded by `ivfflat.max_probes`.

### Gotchas
- A very rare filter value with iterative scans can walk up to `max_scan_tuples` entries and still return fewer than `LIMIT` rows. For rare values, exact search through a B-tree is both faster and complete.
- The planner estimates selectivity for the `WHERE` as usual (lesson 008), and may pick the B-tree plus exact sort on its own when the filter is selective. Look at the plan before adding indexes.

**Drill:** in `drill.sql`, add a filter column: `ALTER TABLE items ADD COLUMN category integer; UPDATE items SET category = id % 50;`. In a `DO` block with `SET LOCAL enable_seqscan = off;`, count the rows of `SELECT id FROM items WHERE category = 7 ORDER BY embedding <=> '[0.5,0.5,0.5,0.5,0.5,0.5,0.5,0.5]' LIMIT 10` and raise `FAIL` unless it's fewer than 10 (with `iterative_scan` off, which is the default). Then `SET LOCAL hnsw.iterative_scan = relaxed_order;` and assert the same query returns exactly 10 rows, all with `category = 7`. Finally, by hand, create a partial HNSW index `WHERE (category = 7)`, turn iterative scans off again, and use `EXPLAIN` to see whether the planner picks it. When it does, the query returns 10 rows without iterative scans. The next `./check.sh` run drops the extra column and index.

---

## Further reading
- [pgvector README (types, operators, HNSW, IVFFlat, iterative scans, filtering)](https://github.com/pgvector/pgvector)
- [pgvector CHANGELOG (which version added what)](https://github.com/pgvector/pgvector/blob/master/CHANGELOG.md)
- [Malkov & Yashunin, "Efficient and robust approximate nearest neighbor search using Hierarchical Navigable Small World graphs"](https://arxiv.org/abs/1603.09320)
- [PostgreSQL: planner method configuration (enable_indexscan, enable_seqscan)](https://www.postgresql.org/docs/current/runtime-config-query.html)
- [PostgreSQL: WITH queries, MATERIALIZED](https://www.postgresql.org/docs/current/queries-with.html)

Back to [the lesson](README.md).
