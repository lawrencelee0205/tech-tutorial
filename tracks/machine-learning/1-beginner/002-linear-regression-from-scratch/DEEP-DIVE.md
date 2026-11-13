# 002 · Deep dive: Linear regression from scratch

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/linreg.py` (or a new test in `test_lesson.py`) that you can check with `uv run pytest 1-beginner/002-linear-regression-from-scratch`.

Contents:
1. [The linear model](#1-the-linear-model)
2. [Mean squared error](#2-mean-squared-error)
3. [Deriving the gradient](#3-deriving-the-gradient)
4. [Gradient descent: batch, stochastic, mini-batch](#4-gradient-descent-batch-stochastic-mini-batch)
5. [The learning rate](#5-the-learning-rate)
6. [The closed form](#6-the-closed-form)
7. [Gradient checking](#7-gradient-checking)

---

## 1. The linear model

### The formula
For one example with features x (a vector of length d):

```
ŷ = w·x + b = w₁x₁ + w₂x₂ + … + w_d x_d + b
```

For all n examples at once, `ŷ = X @ w + b`, with `X` of shape `(n, d)`, `w` of shape `(d,)` and `b` a scalar that broadcasts.

### The bias trick
Appending a column of ones to `X` turns `b` into one more weight:

```
X̃ = [X | 1]        shape (n, d+1)
w̃ = [w ; b]        shape (d+1,)
ŷ = X̃ @ w̃
```

`fit_closed_form` does exactly this with `np.column_stack`. It keeps the maths tidy (one parameter vector), at the cost of mixing the bias into any penalty you add later. Most libraries keep `b` separate for that reason: you usually don't want to regularize the intercept.

### "Linear" means linear in the weights
The model is linear in `w`, not necessarily in the raw inputs. You can feed it `x²`, `log(x)` or `x₁·x₂` as extra columns and it is still linear regression, still solved by the same code. That's how polynomial regression works (`sklearn.preprocessing.PolynomialFeatures`).

### Reading the weights
`w_j` is the change in `ŷ` for a one-unit increase in `x_j`, **holding the other features fixed**. Two cautions:
- The size of `w_j` depends on the units of `x_j`. Compare weights only after standardizing.
- With correlated features (say, height in cm and height in inches), the split of weight between them is unstable. The predictions can be fine while individual weights are meaningless.

**Drill:** add a test that builds `X_poly = np.column_stack([x, x**2])` from a 1-D `x = rng.uniform(-2, 2, 300)` with `y = 1 + 2*x - 3*x**2 + noise`, standardizes the two columns, then fits with `m.fit`. Check that the fitted model's MSE on the data is close to the noise variance, and below what a fit on `x` alone achieves.

---

## 2. Mean squared error

### The formula
```
MSE(w, b) = (1/n) Σᵢ (ŷᵢ − yᵢ)²
```

RMSE = √MSE is in the same units as `y`, so it's the one to report to people. MAE = (1/n) Σ |ŷᵢ − yᵢ| is the other common choice.

### Why squared?
- It is smooth and convex for a linear model, so gradient descent can't get stuck in a bad local minimum.
- If the noise is Gaussian, minimising MSE gives the maximum-likelihood estimate of `w`.
- The minimiser of Σ (c − yᵢ)² over a constant c is the **mean** of y. For absolute error it is the **median**.

That last point tells you how the loss behaves with outliers: one point 100 units off contributes 10,000 to the squared sum and pulls the fit towards it. MAE and the Huber loss (quadratic near zero, linear far away) are more robust.

| Loss | Best constant prediction | Outliers | Smooth? |
|---|---|---|---|
| MSE | mean | very sensitive | yes |
| MAE | median | robust | no (kink at 0) |
| Huber | between the two | robust | yes |

### R², the usual summary
```
R² = 1 − SS_res / SS_tot = 1 − Σ(yᵢ − ŷᵢ)² / Σ(yᵢ − ȳ)²
```
R² compares you with the "always predict the mean" baseline. 1 is perfect, 0 matches the baseline, and on test data it can be **negative**. Like accuracy in lesson 003, it hides scale: R² of 0.9 can still mean errors too large for the business.

**Drill:** add `r2(y_true, y_pred)` to `exercise/linreg.py` and test it against `sklearn.metrics.r2_score` on the `data` fixture after `m.fit`. Add a second test where predicting the constant `y.mean()` gives an R² of exactly 0 (within `pytest.approx`).

---

## 3. Deriving the gradient

### Step by step
Let eᵢ = ŷᵢ − yᵢ = w·xᵢ + b − yᵢ. Then

```
MSE = (1/n) Σᵢ eᵢ²

∂MSE/∂w_j = (1/n) Σᵢ 2 eᵢ · ∂eᵢ/∂w_j = (2/n) Σᵢ eᵢ x_ij
∂MSE/∂b   = (1/n) Σᵢ 2 eᵢ · ∂eᵢ/∂b   = (2/n) Σᵢ eᵢ
```

Stacking the d partial derivatives for w gives the vector form:

```
∇_w MSE = (2/n) Xᵀ e        shape (d, n) @ (n,) -> (d,)
```

That's the chain rule (outer function `e²`, inner function `e = Xw + b − y`) and nothing more. Backpropagation in lesson 007 is this same chain rule applied automatically through many layers.

### Reading the formula
`Xᵀ e` is, for each feature, the sum of "error × feature value". If big positive errors happen where feature j is large, the gradient for `w_j` is large and positive, so the update `w_j -= lr * dw_j` lowers `w_j`. When the gradient is zero, the errors are uncorrelated with every feature, which is the definition of the least-squares solution (section 6).

### Shape checks you should do
| Quantity | Shape |
|---|---|
| `X` | `(n, d)` |
| `error` | `(n,)` |
| `X.T @ error` | `(d,)`, same as `w` |
| `error.sum()` | scalar, same as `b` |

If `error` is `(n, 1)` by accident, `X.T @ error` is `(d, 1)` and `w -= lr * dw` silently broadcasts `w` to `(d, d)` on the first step. See lesson 001, section 1.

### The 2 is a convention
Some texts define the loss as `(1/2n) Σ e²` so the 2 cancels. It changes nothing except the effective learning rate: a factor of 2 in the gradient is the same as doubling `lr`. Keep track of which convention a paper or library uses before copying its learning rate.

**Drill:** add `gradients_mae(X, y, w, b)` for the MAE loss, using `np.sign(error)` in place of `2 * error`. Add a numerical-gradient test modeled on `test_gradients_match_numerical`. (It passes at points where no error is exactly zero; MAE has no derivative there.)

---

## 4. Gradient descent: batch, stochastic, mini-batch

### Three flavours

| Flavour | Gradient from | Steps per epoch | Notes |
|---|---|---|---|
| Batch (the exercise) | all n rows | 1 | smooth loss curve; each step costs a full pass |
| Stochastic (SGD) | 1 row | n | very noisy, cheap steps |
| Mini-batch | B rows (e.g. 32–1024) | n / B | what everyone uses for neural nets |

A mini-batch gradient is an **unbiased estimate** of the full gradient: its average over random batches equals the full gradient. Its noise shrinks as B grows (the standard deviation scales like 1/√B). Matrix hardware makes a batch of 256 cost roughly the same wall time as a batch of 1, which is why mini-batches win.

### Shuffle every epoch
Visit the rows in a fresh random order each epoch:

```python
rng = np.random.default_rng(seed)
for epoch in range(epochs):
    order = rng.permutation(len(X))
    for start in range(0, len(X), batch_size):
        idx = order[start:start + batch_size]
        dw, db = gradients(X[idx], y[idx], w, b)
        w -= lr * dw
        b -= lr * db
```

If the data is sorted (by date, by label), unshuffled batches give gradients that point in systematically different directions, and the model chases whichever batch it saw last.

### Stopping
With SGD the loss never settles exactly, because each step uses a noisy gradient. In practice you:
- decay the learning rate over time (a schedule), or
- stop when the **validation** loss stops improving for a few epochs (early stopping, lesson 008).

A fixed number of epochs, as in `fit`, is fine when you know the problem converges well within it.

### Gotcha: the loss you log
Record the loss consistently. The exercise records the full-data MSE after each step. With mini-batches, people often log the average of the batch losses over the epoch, which mixes losses from different weights. It's cheaper but lags slightly behind the true loss.

**Drill:** add `fit_minibatch(X, y, lr=0.05, epochs=50, batch_size=32, seed=0)` to `exercise/linreg.py`, using the loop above. Add a test that it reaches weights within `atol=0.05` of `[3.0, -2.0]` on the `data` fixture, and that two calls with the same `seed` give identical weights.

---

## 5. The learning rate

### The exact stability limit
For MSE the loss is a quadratic bowl. Write H for its Hessian (the matrix of second derivatives). With the bias column included:

```
H = (2/n) X̃ᵀ X̃
```

Gradient descent with a fixed step converges if and only if

```
0 < lr < 2 / λ_max(H)
```

where λ_max is the largest eigenvalue of H. Above that, the error along the steepest direction is multiplied by a factor with absolute value above 1 each step, and the loss grows geometrically: the `10, 40, 300, 9000, nan` pattern from the lesson.

For the lesson's test data (standardized-looking normal features), `np.linalg.eigvalsh(H)` gives eigenvalues of roughly 1.66, 1.98 and 2.27, so the limit is about 2 / 2.27 ≈ 0.88. That's why `lr=0.1` converges, `lr=0.5` converges very fast, and `lr=1.5` explodes.

### Condition number: why scaling matters
How fast GD converges depends on κ = λ_max / λ_min, the condition number. With the best fixed step, the error shrinks by a factor of about (κ − 1)/(κ + 1) per step. With κ = 1.4 (the test data) that's fast. Multiply one feature by 1000 and κ becomes about a million: a learning rate small enough for the big feature barely moves the weight of the small one. Standardizing (lesson 001) brings κ back towards 1. That is the precise meaning of "unscaled features make training slow".

### Practical recipe
1. Standardize inputs.
2. Try learning rates on a log scale: 1, 0.3, 0.1, 0.03, 0.01.
3. Plot (or print) the loss. Too high: it oscillates or blows up. Too low: a slow, nearly straight line down.
4. Pick the largest rate that decreases smoothly, then maybe halve it.

Adaptive optimizers (Adam, used from lesson 007) scale steps per parameter, which makes them much less sensitive to κ, but they still have a learning rate to tune.

### Gotcha: `nan` is sticky
Once a weight becomes `inf` or `nan`, every later computation is `nan`. Check `np.isfinite(loss)` in your training loop and stop early with a clear error rather than finishing 500 epochs of `nan`.

**Drill:** add a test that computes `H = (2/n) X̃ᵀX̃` for the `data` fixture, then runs `m.fit` with `lr = 0.9 * 2/λ_max` and with `lr = 1.1 * 2/λ_max` for 200 epochs. Assert the first ends with a lower loss than it started and the second ends with a higher one (or a non-finite one).

---

## 6. The closed form

### The normal equations
Setting the gradient to zero, (2/n) X̃ᵀ(X̃w̃ − y) = 0, gives

```
X̃ᵀ X̃ w̃ = X̃ᵀ y
```

If X̃ᵀX̃ is invertible, w̃ = (X̃ᵀX̃)⁻¹ X̃ᵀ y. Geometrically, X̃w̃ is the projection of y onto the column space of X̃, and the residual is orthogonal to every column.

### Don't invert the matrix
Never write `np.linalg.inv(X.T @ X) @ X.T @ y` in real code:
- Forming XᵀX **squares the condition number**, so you lose about twice as many digits as necessary.
- If two columns are (nearly) collinear, XᵀX is (nearly) singular and the inverse is garbage or raises.

`np.linalg.lstsq`, used in `fit_closed_form`, works on X directly via the SVD and returns the minimum-norm solution even when columns are collinear. If you must use the normal equations, `np.linalg.solve(A, b)` beats `inv(A) @ b`.

### Cost and when to use which

| Method | Cost | Use when |
|---|---|---|
| `lstsq` (SVD/QR) | about O(n·d²) | d up to a few thousand, data fits in memory |
| Gradient descent | O(n·d) per epoch | large n or d, streaming data, any differentiable model |
| Ridge closed form | (X̃ᵀX̃ + λI)⁻¹X̃ᵀy | collinear features; always invertible for λ > 0 |

Ridge regression adds λ‖w‖² to the loss. Its closed form adds λ to the diagonal, which also fixes the conditioning. Lesson 008 covers regularization properly.

### A perfect test oracle
On a convex problem with a unique minimum, GD and the closed form must agree. That's what `test_fit_matches_closed_form` checks. The same idea (compare a fast or clever implementation with a slow obviously-correct one) is how you test lesson 001's `pairwise_distances` and lesson 003's metrics.

**Drill:** add a test that duplicates a column (`X_dup = np.column_stack([X, X[:, 0]])`) and calls `m.fit_closed_form(X_dup, y)`. Check that `w[0] + w[2]` is close to 3.0 even though neither weight alone is, and that predictions match the non-duplicated fit. This is collinearity: same predictions, unidentifiable weights.

---

## 7. Gradient checking

### Central differences
For a function f of one variable,

```
forward:  (f(x + ε) − f(x)) / ε          error O(ε)
central:  (f(x + ε) − f(x − ε)) / (2ε)    error O(ε²)
```

The tests use the central form, nudging one weight at a time. For d weights that's 2d loss evaluations, too slow for training but fine for a test.

### Choosing ε
Smaller ε reduces the truncation error but increases floating-point round-off (you subtract two nearly equal numbers and divide by a tiny one). In float64, ε around 1e-6 to 1e-5 is a good balance for central differences. In float32 (PyTorch's default), use something like 1e-3 and expect only 2–3 matching digits, or switch to float64 for the check.

### Compare relatively
Gradients can be large or tiny, so compare with a relative error:

```
rel = |analytic − numeric| / max(|analytic|, |numeric|, tiny)
```

`pytest.approx(numeric, rel=1e-4)` in the tests does this. As a rough guide in float64: below 1e-7 is excellent, around 1e-4 deserves a look, and 1e-2 means a bug.

### What a gradient check catches, and misses
- Catches: a missing factor of 2, a wrong sign, a transposed matrix, a forgotten mean.
- Misses: a bug that appears in **both** the loss and the gradient (if `mse` is wrong, the check compares two wrong things consistently). Test the loss itself against a hand-computed value, as `test_predict_and_mse` does.
- Fails spuriously at kinks (ReLU at 0, `abs` at 0) where no derivative exists.

PyTorch provides `torch.autograd.gradcheck` for the same purpose on custom operations.

**Drill:** write a helper `numerical_gradient(f, params, eps=1e-6)` in `test_lesson.py` that loops over a flat parameter vector and returns the central-difference gradient. Use it to rewrite `test_gradients_match_numerical` in a few lines, then deliberately drop the `2` in your `gradients` and confirm the test fails with a relative error near 0.5.

---

## Further reading
- [numpy: `linalg.lstsq`](https://numpy.org/doc/stable/reference/generated/numpy.linalg.lstsq.html)
- [scikit-learn: Linear models (ordinary least squares, ridge)](https://scikit-learn.org/stable/modules/linear_model.html)
- [Google ML crash course: Linear regression](https://developers.google.com/machine-learning/crash-course/linear-regression)
- [CS231n: Optimization and stochastic gradient descent](https://cs231n.github.io/optimization-1/)
- [Deep Learning book, chapter 4: Numerical computation](https://www.deeplearningbook.org/contents/numerical.html)

Back to [the lesson](README.md).
