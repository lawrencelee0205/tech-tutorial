# 001 · numpy for ML

> Track: `machine-learning` · Level: beginner · Time: ~25 min

## Why it matters (2 min)
Every ML library (scikit-learn, PyTorch, pandas) is built on the same idea: operate on whole arrays at once, never loop over rows in Python. Thinking in shapes and axes is what lets you read model code, spot bugs like a misaligned axis or a leaked label, and reason about what a pipeline actually does to your data.

## Core concepts (8–10 min)

**Shape is everything.** A dataset is usually a 2-D array `X` with shape `(n_samples, n_features)`, plus labels `y` with shape `(n_samples,)`.

**Axis.** `axis=0` collapses rows (one result *per column*); `axis=1` collapses columns (one result *per row*):

```python
X = np.array([[1, 2], [3, 4], [5, 6]])   # shape (3, 2)
X.mean(axis=0)   # [3., 4.]   per feature
X.mean(axis=1)   # [1.5, 3.5, 5.5]   per sample
```

**Broadcasting.** When shapes differ, numpy stretches dimensions of size 1 to match:

```python
X - X.mean(axis=0)          # (3, 2) - (2,)  -> subtracts each column's mean
A[:, None, :] - B[None, :, :]  # (n,1,d) - (1,m,d) -> (n,m,d): every row of A minus every row of B
```

**Vectorize, don't loop.** A Python loop over 1M rows is roughly 100× slower than the equivalent numpy expression.

**Reproducible randomness.** Use `rng = np.random.default_rng(seed)`, not the global `np.random.seed`. Same seed, same shuffle, same experiment.

**Why standardize?** Features on wildly different scales (age 0–100, income 0–1,000,000) make gradient descent slow and distance-based models dominated by the biggest feature. Rescaling to mean 0 and std 1 fixes both.

## Hands-on (10–15 min)
Implement the four functions in `exercise/arrays.py` without Python loops:

1. `standardize`: per-column z-score.
2. `train_test_split`: shuffle and split, keeping `X` and `y` aligned.
3. `one_hot`: class indices to one-hot rows.
4. `pairwise_distances`: the core of k-nearest-neighbours and vector search.

```bash
cd tracks/machine-learning
uv run pytest 1-beginner/001-numpy-for-ml
```

## Check yourself
1. `X` has shape `(1000, 20)`. What's the shape of `X.std(axis=0)`, and of `X.std(axis=1)`?
2. You standardize the **whole** dataset, then split into train and test. What's wrong with that?
3. `pairwise_distances` between 100,000 and 100,000 rows with d=768 using broadcasting. What problem will you hit?

<details>
<summary>Answers</summary>

1. `(20,)` and `(1000,)`.
2. **Data leakage**: the test set's statistics leaked into training. Compute the mean and std on the training set only, then apply them to the test set.
3. Memory: the intermediate `(n, m, d)` array would hold ~7.7 trillion floats. Real systems compute in batches, use the identity ‖a−b‖² = ‖a‖² + ‖b‖² − 2a·b (a single matrix multiply), or an approximate nearest-neighbour index. This is exactly what vector databases do.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (shapes and dtypes, axes and reductions, broadcasting, vectorization, reproducible randomness, standardization), each with a drill
- [numpy broadcasting](https://numpy.org/doc/stable/user/basics.broadcasting.html)

## Next
→ [002 · Linear regression from scratch](../002-linear-regression-from-scratch/)
