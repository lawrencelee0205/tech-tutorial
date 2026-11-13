# 002 · Linear regression from scratch

> Track: `machine-learning` · Level: beginner · Time: ~30 min

## Why it matters (2 min)
Gradient descent is how *every* neural network learns, including the LLMs in the AI track. Linear regression is the smallest model where you can see the whole loop (predict, measure error, compute gradient, update) in about ten lines. After this, "training" stops being magic, and you can reason about learning rates, divergence and loss curves when they show up in bigger systems.

## Core concepts (8–10 min)

**Model.** Predict a number as a weighted sum of features: `ŷ = X @ w + b`.

**Loss.** How wrong are we? Mean squared error: `MSE = mean((ŷ − y)²)`.

**Gradient.** The direction in which the loss increases fastest. For MSE, with `error = ŷ − y`:

```
dw = (2/n) · Xᵀ · error      # one number per feature
db = (2/n) · Σ error
```

**Gradient descent.** Repeatedly step *against* the gradient:

```
repeat:
    dw, db = gradients(X, y, w, b)
    w -= lr * dw
    b -= lr * db
```

**Learning rate (`lr`).** Too small means slow convergence; too big means the loss bounces or explodes (try `lr=1.5` after you finish). Most "my model won't train" bugs are this, or unscaled features (lesson 001's `standardize`).

**Closed form.** Linear regression also has an exact answer (least squares). It's not usable for neural nets, but it's a perfect test oracle: your gradient descent should land on the same weights.

**Gradient check.** The tests compare your gradient against a numerical estimate `(loss(w+ε) − loss(w−ε)) / 2ε`. This is the standard way to catch a bug in hand-written gradients.

## Hands-on (10–15 min)
Implement `predict`, `mse`, `gradients` and `fit` in `exercise/linreg.py`. `fit_closed_form` is already given.

```bash
cd tracks/machine-learning
uv run pytest 1-beginner/002-linear-regression-from-scratch
```

Bonus: print `losses[::50]` and watch the loss fall. Then try `lr=0.001` and `lr=1.5`.

## Check yourself
1. Your loss goes `10, 40, 300, 9000, nan`. What happened, and what's the first fix?
2. Why does the test data have a little random noise added?
3. Why use gradient descent at all, when linear regression has an exact formula?

<details>
<summary>Answers</summary>

1. Divergence: the learning rate is too large, so each step overshoots. Lower `lr` (and make sure features are standardized).
2. Real data is noisy. Without noise the fit is perfect and the test can't show that you recovered the *underlying* weights rather than memorizing points.
3. The exact formula needs a matrix solve, which gets expensive with many features and only exists for linear models with squared loss. Gradient descent works for any differentiable model, including neural networks with billions of parameters.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (the linear model, MSE, the gradient, gradient descent flavours, the learning rate, the closed form, gradient checking), each with a drill
- [Google ML crash course: linear regression](https://developers.google.com/machine-learning/crash-course/linear-regression)

## Next
→ [003 · Train/test split and metrics](../003-train-test-split-and-metrics/)
