# 008 · Deep dive: Overfitting and regularization

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small extension of `exercise/regularization.py` you check with `uv run pytest 2-intermediate/008-overfitting-and-regularization`, usually after adding a test of your own to `test_lesson.py` (use the `m` and `wiggly` fixtures, as the existing tests do).

Contents:
1. [Bias vs variance](#1-bias-vs-variance)
2. [Validation curves](#2-validation-curves)
3. [Learning curves](#3-learning-curves)
4. [The L2 penalty](#4-the-l2-penalty)
5. [Dropout](#5-dropout)
6. [Early stopping](#6-early-stopping)

---

## 1. Bias vs variance

### The decomposition
Suppose `y = f(x) + noise`, with noise of mean 0 and variance σ². Train the same recipe on many different training sets and call the prediction at a fixed point `f̂(x)`. For squared error, averaged over training sets and noise:

```
E[(y − f̂(x))²] = (f(x) − E[f̂(x)])²  +  Var[f̂(x)]  +  σ²
                  └──── bias² ────┘     └ variance ┘    └ irreducible ┘
```

- **Bias²**: how far the *average* model is from the truth. A straight line fitted to `sin(3x)` is wrong on average, however much data you give it.
- **Variance**: how much the model changes when you swap the training set. A degree-12 polynomial on 20 points changes wildly.
- **σ²**: noise in the labels. No model beats it. In the `wiggly` fixture σ = 0.3, so the best possible MSE is about 0.09.

The decomposition is exact for squared error only. For 0/1 loss there are several competing definitions, none as clean. The intuition carries over anyway.

### What the knobs do

| Change | Bias | Variance |
|---|---|---|
| More capacity (degree, width, depth) | down | up |
| Stronger regularization (α, dropout, earlier stop) | up | down |
| More training data | unchanged | down |
| Better features | usually down | depends |
| Averaging several models (bagging, ensembles) | unchanged | down |

More data only fights variance. That's why the learning curve (section 3) tells you whether collecting data is worth it.

### You can't measure it on real data
The decomposition needs many independent training sets and the true `f`. In practice you have one dataset, so you read bias and variance indirectly: train error ≈ bias (plus noise), the train/validation gap ≈ variance. On synthetic data you *can* measure it directly, which is the drill.

### Gotcha: big models don't always follow the U
Very overparameterized networks, trained to zero training error, sometimes see validation error fall *again* past the point where they can interpolate the data ("double descent", Belkin et al., 2019). It doesn't make regularization useless: weight decay, early stopping and data augmentation are still in every large training recipe. It means "more parameters" is not by itself a diagnosis.

**Drill:** add `bias_variance(alpha, degree=12, n_train=20, reps=200, seed=1)` to `exercise/regularization.py`. With `rng = np.random.default_rng(seed)`, repeat `reps` times: draw `x = rng.uniform(-1, 1, n_train)`, `y = np.sin(3*x) + rng.normal(scale=0.3, size=n_train)`, fit `ridge_fit` on `polynomial_features(x, degree)` and predict on `grid = np.linspace(-1, 1, 50)`. Stack the predictions into `P` of shape `(reps, 50)` and return `bias2 = mean((P.mean(0) − sin(3·grid))²)` and `variance = mean(P.var(0))`. Test that over `alpha` in `[1e-3, 1e-1, 10]` bias² strictly increases and variance strictly decreases (in our run: bias² 0.004 → 0.024 → 0.29, variance 0.63 → 0.07 → 0.024).

---

## 2. Validation curves

### Sweep on a log scale
Regularization strength acts multiplicatively, so sweep it geometrically: `np.logspace(-8, 2, 11)` as in the test, not `np.linspace`. Then refine around the best value with a finer grid if it matters.

The knob can be anything that controls capacity:

| Model | Knob | More capacity when |
|---|---|---|
| Polynomial / ridge | degree, α | degree up, α down |
| k-nearest neighbours | k | k down |
| Decision tree | `max_depth`, `min_samples_leaf` | depth up, leaf size down |
| Neural network | width, depth, dropout, weight decay, epochs | first two up, the rest down (epochs up) |
| SVM (RBF) | `C`, `gamma` | both up |

### Reading the curve
- Train error should never get worse as capacity grows. For ridge this is guaranteed: a smaller α can always reach a lower training loss. If your train curve isn't monotone, suspect a bug or an optimizer that didn't converge.
- The left end of the val curve (high capacity) shows variance; the right end shows bias.
- A wide flat bottom means the choice doesn't matter much. A sharp V means it does, and your validation set had better be big enough to locate it.

### The one-standard-error rule
With cross-validation you get a mean and a standard error for each setting. The best mean is partly luck. A common, more conservative choice (Hastie, Tibshirani and Friedman, *Elements of Statistical Learning*, section 7.10) is the **simplest** model whose mean error is within one standard error of the best. You give up almost nothing on average and get a model less tuned to the validation noise.

### Selection bias
The minimum of the validation curve is an optimistic estimate of that model's error, because you chose it for being lowest. The more settings you try, the bigger the bias. That's why the test set stays out of this process entirely (Check yourself, question 3).

### In scikit-learn
`sklearn.model_selection.validation_curve(estimator, X, y, param_name=..., param_range=..., cv=5)` returns train and validation score arrays of shape `(n_settings, n_folds)`. Note it returns **scores** (higher is better), so for MSE you pass `scoring="neg_mean_squared_error"` and flip the sign.

**Drill:** add `degree_curve(x_tr, y_tr, x_val, y_val, degrees, alpha=0.0)` that builds `polynomial_features` for each degree and reuses your `validation_curve` with `[alpha]`. Return `(train_err, val_err)`, one entry per degree. Test on the `wiggly` fixture with `degrees = range(1, 13)`: train error is non-increasing (allow `1e-12`), the best degree is between 3 and 6, and the degree-12 validation error is more than twice the best (in our run the best degree was 3 and the ratio about 3).

---

## 3. Learning curves

### Shape tells you what to do

| Picture | Diagnosis | Will more data help? |
|---|---|---|
| Big gap; val falling as n grows; train rising | high variance | yes |
| Both high and close together, flat | high bias | no: more capacity or better features |
| Both low and close | good fit | only a little |
| Val error *rises* with n | something is wrong | check for leakage or a distribution shift in the later data |

Train error usually **rises** with n: memorising 10 points is easy, 400 is not. The two curves meet from opposite sides, both heading towards the error of the best model in the class (plus noise).

### Extrapolating cost
Learning curves are often roughly power laws: error ≈ a + b·n^(−c). Plot on log-log axes and you can estimate what 10× more data would buy before paying for labels. Treat the extrapolation as a guess, not a promise.

### Making it honest
- Keep the validation set **fixed** across sizes, so only the training size changes.
- Small n is noisy: repeat with several random subsets per size (sklearn does this per CV fold) and plot the mean with a band.
- For neural networks, retune at least the epochs (or use early stopping) at each size. A fixed epoch count overtrains small sets and undertrains large ones.

### In scikit-learn
`sklearn.model_selection.learning_curve(estimator, X, y, train_sizes=np.linspace(0.1, 1.0, 5), cv=5)` returns `(train_sizes_abs, train_scores, test_scores)`. `LearningCurveDisplay.from_estimator` (scikit-learn 1.2+) plots it.

**Drill:** add `learning_curve(x_pool, y_pool, x_val, y_val, sizes, degree, alpha)` that, for each `n` in `sizes`, fits on the first `n` pool points and returns `(train_err, val_err)` (reuse `validation_curve` with `[alpha]`). Test with a pool from `np.random.default_rng(1)` (400 points of `sin(3x) + N(0, 0.3²)`), the `wiggly` validation set, `sizes = [10, 20, 50, 100, 200, 400]` and `alpha=1e-3`. For `degree=8`: the gap at 400 is under a fifth of the gap at 10, and train error at 400 is above train error at 10. For `degree=1`: the validation error at 400 is more than twice the degree-8 one (a high-bias model stays bad however much data it gets).

---

## 4. The L2 penalty

### The objective and its solution
With X centred (so the bias drops out) the exercise minimises

```
‖y − Xw‖² + α·‖w‖²
```

Setting the gradient to zero gives `(XᵀX + αI)·w = Xᵀy`. Adding αI makes the matrix positive definite for any α > 0, so the system always has a unique solution, even with more features than rows or perfectly correlated columns. That is ridge's original purpose (Hoerl and Kennard, 1970).

### What it shrinks: the SVD view
Write the centred `X = U·D·Vᵀ` with singular values `d_j`. Ridge's fitted values are

```
ŷ = Σ_j  u_j · (d_j² / (d_j² + α)) · u_jᵀ y
```

Directions with large `d_j` (where the data varies a lot) are barely shrunk. Directions with small `d_j` (poorly determined, noise-prone) are shrunk hard. The **effective degrees of freedom** are

```
df(α) = Σ_j d_j² / (d_j² + α)
```

which is the number of features at α = 0 and falls towards 0 as α grows. It's the honest measure of model size for a regularized model.

### A Bayesian reading
Ridge is the MAP estimate with Gaussian noise of variance σ² and a prior `w ~ N(0, τ²I)`, where α = σ²/τ². A strong penalty means a confident prior that weights are small.

### Scale your features
The penalty treats every weight equally, so it depends on units. On `[-1, 1]`, `x¹²` is tiny, so its weight must be huge to matter, and the penalty crushes it far more than `x`. Standardize features (fit the scaler on train only, lesson 006) before ridge unless you have a reason not to.

### L2 vs L1 vs weight decay

| | Penalty | Effect | Library |
|---|---|---|---|
| Ridge | `α·Σ w²` | shrinks all weights, none exactly zero | `sklearn.linear_model.Ridge` |
| Lasso | `α·Σ abs(w)` | sets some weights exactly to 0 (feature selection) | `Lasso` |
| Elastic net | a mix of both | sparse, but stable with correlated features | `ElasticNet` |
| Weight decay | `θ ← θ − lr·λ·θ` each step | same as L2 for plain SGD | `weight_decay=` on a torch optimizer |

Two real gotchas:
- **scikit-learn scales them differently.** `Ridge` minimises `‖y − Xw‖² + α‖w‖²` (matches the exercise), but `Lasso` minimises `(1 / (2·n_samples))·‖y − Xw‖² + α‖w‖₁`. The same α number means very different strengths.
- **Adam's `weight_decay` is not weight decay.** `torch.optim.Adam(weight_decay=λ)` adds `λ·θ` to the gradient, which Adam then divides by its running scale, so large-gradient weights are barely decayed. `AdamW` applies the decay directly to the weights, separate from the adaptive step (Loshchilov and Hutter, ICLR 2019). Use `AdamW` when you want weight decay with Adam.

Also: don't decay biases or normalisation-layer weights in large nets. The bias reasoning from Check yourself question 2 applies there too. Production training code passes two parameter groups to the optimizer for this.

**Drill:** add a test that `ridge_fit` matches `sklearn.linear_model.Ridge(alpha=a).fit(X, y)` (`coef_` and `intercept_`, `atol=1e-6`) on `polynomial_features(x, 5)` from `wiggly` for `a` in `[0.01, 1, 100]`. Then add `effective_dof(X, alpha)` using `np.linalg.svd(X - X.mean(0), compute_uv=False)` and test that it equals 5 at `alpha=0`, strictly decreases over `[0, 0.01, 1, 100]`, and equals the trace of `Xc @ np.linalg.solve(Xc.T @ Xc + alpha*I, Xc.T)` at `alpha=1`.

---

## 5. Dropout

### What PyTorch actually does
In training mode, `nn.Dropout(p)` zeroes each element independently with probability `p` and **multiplies the survivors by 1/(1 − p)**. With `p = 0.5` an input of ones comes out as a mix of 0s and 2s. The scaling keeps each activation's expected value unchanged, so in eval mode the layer can simply return its input. This is "inverted dropout". The original paper instead scaled the weights at test time; the result is the same in expectation.

A notation trap: in the paper (Srivastava et al., 2014), `p` is the probability of **keeping** a unit. In PyTorch, Keras and most code, `p` is the probability of **dropping** it. `p = 0.8` means opposite things.

### Why it regularizes
- Each step trains a different random sub-network, so a unit can't rely on one specific partner being present ("co-adaptation").
- The full network at test time behaves roughly like an average over the exponentially many sub-networks: cheap ensembling.
- For linear models, dropout on the inputs is approximately an adaptive L2 penalty.

### Practical settings

| Where | Typical `p` |
|---|---|
| Hidden layers of an MLP | 0.1 to 0.5 (the paper used 0.5) |
| Inputs | 0 to 0.2 |
| Transformers (lesson 009) | about 0.1 (the original Transformer used 0.1) |
| Large models pretrained on huge data | often 0: there's little overfitting to fight |

### Gotchas
- **`model.eval()` is the switch, not `torch.no_grad()`.** Forget it and predictions are random and scaled. `test_dropout_only_in_training` checks exactly this.
- **Training loss looks worse with dropout.** The train loss is measured with units dropped. Compare train and validation in eval mode if you want a fair gap.
- **Dropout and BatchNorm** interact badly when dropout comes right before a BatchNorm layer: the variance BatchNorm learns in training doesn't match eval mode. Put dropout after the last BatchNorm, or use one or the other.
- **MC dropout:** keeping dropout on at inference and averaging many forward passes gives a rough uncertainty estimate (Gal and Ghahramani, 2016). You'd switch only the `Dropout` modules to train mode, not the whole model.

**Drill:** write `class MyDropout(nn.Module)` in `exercise/regularization.py`: in training mode, build `mask = (torch.rand_like(x) >= self.p).to(x.dtype)` and return `x * mask / (1 - self.p)`; in eval mode (or when `p == 0`) return `x` unchanged. Test with `torch.manual_seed(0)` and `p = 0.3` on `torch.ones(100_000)`: the mean is within 0.01 of 1, the fraction of zeros is within 0.01 of 0.3, and in eval mode the output equals the input exactly.

---

## 6. Early stopping

### Why it works
Training with gradient descent from small initial weights walks from a simple model towards a complex one. Stopping early keeps the weights closer to their start, which is a form of capacity control. For linear least squares trained by gradient descent from zero, stopping after `t` steps with learning rate `η` behaves much like ridge with α roughly proportional to `1/(η·t)` (Goodfellow, Bengio and Courville, *Deep Learning*, chapter 7). The number of epochs is a regularization knob you get for free.

### The deepcopy is not optional
`model.state_dict()` returns tensors that **share storage** with the live parameters. Keep it without copying and the next `optimizer.step()` changes your "best" snapshot too, so restoring does nothing:

```python
best_state = model.state_dict()                  # WRONG: a view of the live weights
best_state = copy.deepcopy(model.state_dict())   # right: a frozen snapshot
```

The last assertion of `test_early_stopping_restores_best_weights` catches exactly this bug. For large models, save the checkpoint to disk with `torch.save(model.state_dict(), path)` instead of holding a copy in memory.

### Settings that matter in practice

| Setting | Why |
|---|---|
| `patience` | validation loss is noisy; too small stops on a random blip |
| `min_delta` | ignore "improvements" smaller than the noise |
| Evaluate every N steps | large datasets: one epoch may be hours |
| Which metric | the one you care about (accuracy, F1), not necessarily the loss |
| Restore best weights | otherwise you ship the model from `patience` epochs *after* the best |

Keras's `EarlyStopping` callback exposes `patience`, `min_delta` and `restore_best_weights`, and that last one defaults to `False`. Libraries like gradient-boosted trees (`early_stopping_rounds` in XGBoost and LightGBM) use the same idea.

### Gotchas
- The validation set used for early stopping is now part of model selection. Its score is optimistic. Report a separate test score.
- Once you know the best epoch, retraining on train + validation for that many epochs is a common trick to use all data. It's a heuristic: with more data, the best epoch count shifts.
- Combining with a learning-rate schedule: a plateau that a later LR drop would break through can trigger the stop too early. Increase `patience` or reduce the LR on plateau first (`torch.optim.lr_scheduler.ReduceLROnPlateau`).

**Drill:** add a keyword `min_delta: float = 0.0` to `train_with_early_stopping`, and count an epoch as an improvement only when `val < best_val - min_delta`. The existing test must still pass. Add a test using the same setup as `test_early_stopping_restores_best_weights` with `min_delta=1.0`: since only the first epoch can improve on infinity by that much, assert `best_epoch == 0` and `len(history["val"]) == 101`, and that the restored model's validation loss equals `history["val"][0]`.

---

## Further reading
- [scikit-learn: Validation curves and learning curves](https://scikit-learn.org/stable/modules/learning_curve.html)
- [scikit-learn: Ridge regression and Lasso](https://scikit-learn.org/stable/modules/linear_model.html)
- [PyTorch: `torch.nn.Dropout`](https://pytorch.org/docs/stable/generated/torch.nn.Dropout.html)
- [PyTorch: `torch.optim.AdamW`](https://pytorch.org/docs/stable/generated/torch.optim.AdamW.html)
- [Srivastava et al., Dropout: A Simple Way to Prevent Neural Networks from Overfitting (JMLR, 2014)](https://jmlr.org/papers/v15/srivastava14a.html)
- [Loshchilov and Hutter, Decoupled Weight Decay Regularization (2017)](https://arxiv.org/abs/1711.05101)
- [Hastie, Tibshirani and Friedman, The Elements of Statistical Learning (free PDF)](https://hastie.su.domains/ElemStatLearn/)
- [Goodfellow, Bengio and Courville, Deep Learning, chapter 7: Regularization](https://www.deeplearningbook.org/contents/regularization.html)

Back to [the lesson](README.md).
