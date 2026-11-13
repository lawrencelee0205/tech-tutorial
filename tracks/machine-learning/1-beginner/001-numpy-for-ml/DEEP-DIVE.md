# 001 · Deep dive: numpy for ML

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/arrays.py` (or a new test in `test_lesson.py`) that you can check with `uv run pytest 1-beginner/001-numpy-for-ml`.

Contents:
1. [Shapes, dtypes and memory layout](#1-shapes-dtypes-and-memory-layout)
2. [Axes and reductions](#2-axes-and-reductions)
3. [Broadcasting](#3-broadcasting)
4. [Vectorization and the matrix-multiply trick](#4-vectorization-and-the-matrix-multiply-trick)
5. [Reproducible randomness](#5-reproducible-randomness)
6. [Standardization](#6-standardization)

---

## 1. Shapes, dtypes and memory layout

### What an array really is
An `ndarray` is a flat block of memory plus metadata: a `shape`, a `dtype` (the type of every element) and `strides` (how many bytes to jump to move one step along each axis). Reshaping, transposing and basic slicing usually change only the metadata, so they are nearly free.

```python
import numpy as np

X = np.arange(6, dtype=np.float64).reshape(2, 3)
X.shape, X.dtype, X.strides   # (2, 3), float64, (24, 8): 8 bytes per float, 24 per row
X.T.strides                   # (8, 24): same memory, axes swapped
```

### The shapes you meet in ML

| Thing | Shape | Note |
|---|---|---|
| Feature matrix `X` | `(n_samples, n_features)` | one row per example |
| Labels `y` | `(n_samples,)` | 1-D, not `(n, 1)` |
| Linear weights `w` | `(n_features,)` | `X @ w` gives `(n_samples,)` |
| One-hot labels | `(n_samples, n_classes)` | what `one_hot` returns |
| Image batch (PyTorch) | `(batch, channels, height, width)` | lesson 007 onward |

### The `(n,)` vs `(n, 1)` trap
This is the most common silent bug in hand-written ML code:

```python
y = np.array([1.0, 2.0, 3.0])          # (3,)
y_pred = np.array([[1.1], [1.9], [3.2]])  # (3, 1), e.g. from a model that kept a column
(y_pred - y).shape                     # (3, 3): broadcasting, not an error!
```

The loss is then computed over 9 numbers instead of 3. No exception is raised. Fix it at the source with `y_pred.ravel()` or `y_pred[:, 0]`, and assert shapes in tests.

### Views vs copies
- Basic slicing (`X[1:, :2]`, `X[:, 0]`) returns a **view**. Writing to it writes to `X`.
- Fancy indexing (`X[[0, 2]]`, `X[mask]`) returns a **copy**.
- `np.shares_memory(a, b)` tells you which you have.

`train_test_split` uses fancy indexing (`X[train_idx]`), so the splits are independent copies. That matters: you can scale `X_train` in place without touching `X`.

### dtypes
numpy defaults to `float64`; PyTorch defaults to `float32`. Mixing them silently up-casts in numpy and raises in some PyTorch ops. `int` arrays are a trap for in-place maths: `a = np.arange(3); a -= 0.5` raises a casting error, because the result cannot be stored back into an integer array without rounding. Note that the test for `train_test_split` passes an integer `X` (`np.arange`), so your code must not assume floats.

**Drill:** add a test that calls `m.standardize` on an integer array (`np.arange(12).reshape(4, 3)`) and checks the result is `float64` with column means near 0. Then add a test asserting that changing `X_tr[0, 0]` after `m.train_test_split` leaves the original `X` unchanged.

---

## 2. Axes and reductions

### The rule
A reduction along `axis=k` removes dimension `k` from the shape. For `X` with shape `(n, d)`:

| Call | Result shape | Meaning |
|---|---|---|
| `X.sum()` | `()` | one number |
| `X.sum(axis=0)` | `(d,)` | per feature (down the rows) |
| `X.sum(axis=1)` | `(n,)` | per sample (across the columns) |
| `X.sum(axis=0, keepdims=True)` | `(1, d)` | same values, kept 2-D |
| `X.sum(axis=-1)` | `(n,)` | last axis, works for any number of dimensions |

For 3-D arrays think "which axis disappears". In `pairwise_distances` the diff has shape `(n, m, d)`, and you sum over `d` (`axis=-1`) to get `(n, m)`.

### `keepdims` makes broadcasting safe
```python
row_sums = X.sum(axis=1, keepdims=True)   # (n, 1)
X / row_sums                              # each row divided by its own sum
X / X.sum(axis=1)                         # (n, d) / (n,): wrong or a shape error
```
The second form only "works" when `n == d`, and then it divides by the wrong thing. `keepdims=True` keeps the reduced axis as size 1 so it broadcasts back along the right dimension. Softmax is written this way (subtract `max(axis=-1, keepdims=True)` first for stability).

### Reductions worth knowing
- `argmax(axis=1)`: predicted class from a probability matrix. The inverse of `one_hot`: `one_hot(y, k).argmax(axis=1)` gives back `y`.
- `np.nanmean`, `np.nanmedian`: ignore NaNs (lesson 006 uses `nanmedian`).
- `np.bincount(y)`: class counts for non-negative integer labels. `np.bincount(y) / len(y)` gives class frequencies.
- `std` uses `ddof=0` by default (divide by `n`). pandas uses `ddof=1` (divide by `n − 1`). Comparing the two gives slightly different numbers and confuses people every week.

**Drill:** write `class_balance(y, num_classes)` in `exercise/arrays.py` that returns the fraction of each class, using `one_hot(...).mean(axis=0)`. Test it against `np.bincount(y, minlength=num_classes) / len(y)`, including a class that never appears.

---

## 3. Broadcasting

### The algorithm
numpy compares shapes from the **last** dimension backwards. Two dimensions are compatible when they are equal or one of them is 1. A missing leading dimension counts as 1. The result takes the larger size at each position.

```
X               (1000, 20)
X.mean(axis=0)        (20,)   -> treated as (1, 20) -> OK, result (1000, 20)

A[:, None, :]   (5, 1, 3)
B[None, :, :]   (1, 4, 3)     -> result (5, 4, 3)

X               (1000, 20)
X.mean(axis=1)      (1000,)   -> treated as (1, 1000): 20 vs 1000 -> ValueError
```

`None` (same as `np.newaxis`) inserts a size-1 axis. `A[:, None, :]` reads "every row of A, then a slot for B's rows".

### No copying happens
Broadcasting uses a stride of 0 along stretched axes, so `X - mean` does not build a `(1000, 20)` array of means. The **result** is still full size, though. In `pairwise_distances` the `(n, m, d)` difference array is real and allocated, which is the memory problem from the lesson's question 3.

### Patterns you'll reuse

| Goal | Expression | Shapes |
|---|---|---|
| Centre columns | `X - X.mean(axis=0)` | `(n,d) - (d,)` |
| Normalize rows to unit length | `X / np.linalg.norm(X, axis=1, keepdims=True)` | `(n,d) / (n,1)` |
| Compare every pair | `a[:, None] > b[None, :]` | `(n,1)` vs `(1,m)` → `(n,m)`; lesson 003's ROC-AUC |
| Outer product | `u[:, None] * v[None, :]` | same as `np.outer(u, v)` |
| One-hot by comparison | `(y[:, None] == np.arange(k)).astype(float)` | `(n,1)` vs `(k,)` → `(n,k)` |

### Gotcha: broadcasting hides bugs
A shape mistake that broadcasts never raises. Two habits catch it:
1. Write the expected shape as a comment next to every non-trivial line.
2. `assert out.shape == (n, m)` in tests, as `test_pairwise_distances` does.

**Drill:** implement `one_hot` a second way using the comparison pattern from the table (`labels[:, None] == np.arange(num_classes)`). Add a test that both versions agree on random labels from `rng.integers(0, 5, 100)`. Then check what each does with label `-1`: one silently picks the last class, the other gives an all-zero row. Decide which you prefer and assert it.

---

## 4. Vectorization and the matrix-multiply trick

### Why loops are slow
A Python loop pays interpreter overhead per element: type checks, boxing each float into a Python object, a dictionary lookup per attribute. A numpy expression runs one compiled loop over raw memory and can use SIMD instructions. The speed-up is usually 10× to 100×, and more for matrix multiply, which calls an optimized BLAS library.

### Memory-bound vs compute-bound
Broadcasting `pairwise_distances` creates an `(n, m, d)` temporary. For 100,000 × 100,000 rows with `d = 768` that is 7.68 × 10¹² floats, about 61 TB in float64. Even for sizes that fit, you write and read that whole array, so the code is limited by memory bandwidth, not arithmetic.

### The identity that fixes it
For vectors a and b:

```
‖a − b‖² = ‖a‖² + ‖b‖² − 2 a·b
```

Applied to all pairs at once, the cross term is a single matrix product:

```python
def sq_dists(A, B):
    a2 = (A**2).sum(axis=1)[:, None]   # (n, 1)
    b2 = (B**2).sum(axis=1)[None, :]   # (1, m)
    return a2 + b2 - 2 * A @ B.T       # (n, m); peak memory O(n*m), not O(n*m*d)
```

Two production gotchas:
- **Small negative values.** Floating-point cancellation can give `-1e-15` for (nearly) identical points, and `np.sqrt` of that is `nan`. Clip with `np.maximum(d2, 0)` before the square root.
- **Precision.** For points very close together, the subtraction loses digits that the broadcasting version keeps. scikit-learn's `euclidean_distances` uses this trick and documents the precision trade-off.

For very large `n` and `m`, process `A` in batches of rows and keep only what you need (for k-NN, the `k` smallest per row with `np.argpartition`). Beyond that, vector databases use approximate indexes.

### Cosine similarity is the same trick
If rows are normalized to unit length, `A @ B.T` is the cosine similarity matrix, and `‖a − b‖² = 2 − 2 cos(a, b)`. That's why embedding search can use either.

### Measuring it
```python
import timeit
rng = np.random.default_rng(0)
A, B = rng.normal(size=(500, 64)), rng.normal(size=(400, 64))
timeit.timeit(lambda: pairwise_distances(A, B), number=10)
```
Measure before and after. Never assume.

**Drill:** add `pairwise_distances_fast(A, B)` to `exercise/arrays.py` using the identity above (with the clip). Add a test that it matches `m.pairwise_distances` with `np.testing.assert_allclose(..., atol=1e-9)` on random data, and that `pairwise_distances_fast(A, A)` has a diagonal of (near) zeros and no `nan`.

---

## 5. Reproducible randomness

### `Generator`, not global state
```python
rng = np.random.default_rng(42)   # a Generator using the PCG64 bit generator
rng.permutation(10)
rng.normal(size=(3, 2))
rng.integers(0, 5, size=100)      # high bound is exclusive
```

The legacy `np.random.seed(42)` + `np.random.rand()` style sets one hidden global state. Any library call that also draws from it changes your results, and two parts of your code can't have independent streams. Passing a `Generator` (or a seed) explicitly makes every function reproducible on its own, which is why `train_test_split` takes `seed`.

### Independent streams
When you need several independent sources (one per worker, one per fold):

```python
parent = np.random.default_rng(42)
children = parent.spawn(4)        # numpy 1.25+; or use np.random.SeedSequence(42).spawn(4)
```

Don't use `seed`, `seed + 1`, `seed + 2`. It works in practice with PCG64, but spawning is the documented way to get statistically independent streams.

### What "reproducible" covers, and what it doesn't
- Same numpy version + same seed + same code path = same numbers. numpy does not promise that `Generator` methods give the same stream across versions; the legacy `RandomState` is kept frozen for code that needs that.
- Reproducing a split exactly matters for debugging. It is not a substitute for checking that results are stable **across** seeds. A model that only looks good with `seed=0` is a lucky split (lesson 003 and its cross-validation).
- scikit-learn uses `random_state=` for the same idea. PyTorch has its own state (`torch.manual_seed`), covered in lesson 007.

### Gotcha: shuffling `X` and `y` separately
```python
rng.shuffle(X); rng.shuffle(y)    # two different permutations: labels no longer match rows
```
Always shuffle one index array and apply it to both, as `train_test_split` does with `order`. The test `X_te[:, 0] // 2 == y_te` exists to catch exactly this.

**Drill:** add a `stratify: bool = False` option to `train_test_split` that, when true, splits each class separately so the test set keeps the class ratio. Test it on `y = np.array([0]*90 + [1]*10)` with `test_ratio=0.2`: the test set must contain exactly 2 positives, for several seeds. (Lesson 003 does the same idea for k folds.)

---

## 6. Standardization

### The formula
For each column j, using training rows only:

```
μ_j = mean of column j
σ_j = sqrt( mean( (x_ij − μ_j)² ) )      # population std, ddof=0
z_ij = (x_ij − μ_j) / σ_j
```

After this, each column has mean 0 and std 1. scikit-learn's `StandardScaler` uses the same `ddof=0` definition.

### Why it helps
- **Gradient descent.** The loss surface of a linear model is a bowl whose shape depends on the feature scales. Very different scales stretch it into a long thin valley, and one learning rate can't suit both directions. Standardizing makes the bowl roughly round. Lesson 002 shows the maths.
- **Distances.** In `pairwise_distances`, a column in the millions dominates a column in the tens. After standardization each feature contributes on a comparable scale.
- **Regularization.** L2 penalties (lesson 008) punish large weights. Unscaled features need large or tiny weights for reasons unrelated to importance.

### When it doesn't matter, or isn't enough

| Situation | What to do |
|---|---|
| Tree models (random forest, gradient boosting) | Scaling isn't needed: splits only care about order |
| Heavy outliers | Mean and std get pulled; `RobustScaler` uses median and interquartile range |
| Skewed positive values (income, counts) | `np.log1p(x)` first, then standardize |
| Sparse data (bag of words) | Don't centre: subtracting the mean makes every zero non-zero |
| Constant column (σ = 0) | Map to 0, as the exercise does, or drop the column |

### The leakage rule, in code
Fit on train, apply to everything:

```python
mu, sigma = X_train.mean(axis=0), X_train.std(axis=0)
sigma = np.where(sigma == 0, 1.0, sigma)
Z_train = (X_train - mu) / sigma
Z_test = (X_test - mu) / sigma        # test uses TRAIN statistics
```

The lesson's `standardize` computes and applies the statistics in one call, which is fine for learning but can't be used safely on new data. Splitting it into a "fit" and an "apply" step is the shape of every scikit-learn transformer (lesson 005).

### Gotcha: the near-zero std
`np.where(std == 0, ...)` catches exact zeros. A column that is constant apart from floating-point noise can have `std = 1e-17`, and dividing by it blows tiny noise up to values near ±1. Some code uses a tolerance instead (`std < 1e-12`).

**Drill:** split `standardize` into `fit_standardizer(X) -> (mean, std)` and `apply_standardizer(X, mean, std)`, keeping `standardize` working as `apply_standardizer(X, *fit_standardizer(X))`. Add a test: fit on `X_train` from `m.train_test_split`, apply to `X_test`, and check the result matches `sklearn.preprocessing.StandardScaler().fit(X_train).transform(X_test)`.

---

## Further reading
- [numpy: Broadcasting](https://numpy.org/doc/stable/user/basics.broadcasting.html)
- [numpy: Indexing on ndarrays (views vs copies)](https://numpy.org/doc/stable/user/basics.indexing.html)
- [numpy: Random Generator](https://numpy.org/doc/stable/reference/random/generator.html)
- [numpy: Parallel random number generation](https://numpy.org/doc/stable/reference/random/parallel.html)
- [scikit-learn: Preprocessing data](https://scikit-learn.org/stable/modules/preprocessing.html)

Back to [the lesson](README.md).
