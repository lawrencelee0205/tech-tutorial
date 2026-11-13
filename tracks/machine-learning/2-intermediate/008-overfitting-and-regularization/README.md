# 008 · Overfitting and regularization

> Track: `machine-learning` · Level: intermediate · Time: ~30 min

## Why it matters (2 min)
A model with enough capacity can memorise any training set, noise included, and then fails on new data. Overfitting is the default failure of flexible models, from a 12th-degree polynomial to a billion-parameter network. Recognising it from a pair of loss curves, and choosing the right fix (more data, a simpler model, a penalty, or stopping earlier), is a diagnosis no library makes for you.

## Core concepts (8–10 min)

**Bias vs variance.**

| | Train error | Validation error | Diagnosis | Try |
|---|---|---|---|---|
| Underfitting (high bias) | high | high | model too simple | more capacity, better features |
| Good fit | low | low, close to train | | ship it |
| Overfitting (high variance) | very low | much higher | memorised noise | more data, regularise, simplify |

**Validation curve.** Sweep one "capacity knob" and plot both errors. Train error always improves with capacity; validation error is **U-shaped**. You want the bottom of the U, chosen on validation data, never on test.

```
error │\                     ← validation
      │ \        ___/
      │  \______/
      │ \___                 ← train
      │     \_______________
      └──────────────────────  capacity (less regularization →)
```

**Learning curve.** Plot both errors against *training set size*. If the gap closes as data grows, more data will help. If both are high and flat, more data won't; you need a better model or features.

**Three regularisers:**

- **L2 penalty (ridge / weight decay).** Minimise `loss + α·‖w‖²`. Big weights are what let a polynomial whip through every noisy point; the penalty keeps them small. α = 0 is plain least squares. In PyTorch: `weight_decay=` on the optimizer (prefer `AdamW` for Adam).
- **Dropout.** During training, randomly zero a fraction `p` of activations so no neuron can rely on a specific partner; it acts like averaging many thinned networks. At prediction time dropout is off, which is why `model.eval()` matters.
- **Early stopping.** Track validation loss each epoch; stop when it hasn't improved for `patience` epochs and **restore the best weights**. Cheap, and almost always worth having.

## Hands-on (10–15 min)
Implement `exercise/regularization.py`:

1. `polynomial_features`, `ridge_fit` (closed form, bias unpenalised), `validation_curve`.
2. `make_mlp` with dropout layers.
3. `train_with_early_stopping`, which returns the loss history and restores the best weights.

```bash
cd tracks/machine-learning
uv run pytest 2-intermediate/008-overfitting-and-regularization
```

Bonus: print `train_err` and `val_err` from the validation-curve test side by side and find the bottom of the U.

## Check yourself
1. Train accuracy 99%, validation 72%. Name three things you could try.
2. Why isn't the bias term penalised in ridge regression?
3. You pick α by checking which value scores best on the test set. What's wrong, and what should you do instead?

<details>
<summary>Answers</summary>

1. Any of: get more training data, increase regularization (α, dropout, weight decay), use a smaller model or fewer features, early stopping, data augmentation.
2. The bias only shifts predictions up or down to match the average of `y`; it can't create wiggles. Penalising it would just bias every prediction toward zero.
3. The test set has now been used for model selection, so its score is optimistically biased and no longer an honest estimate. Choose α on a validation split or with cross-validation; touch the test set once at the end.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (bias vs variance, validation curves, learning curves, the L2 penalty, dropout, early stopping), each with a drill
- [scikit-learn: validation and learning curves](https://scikit-learn.org/stable/modules/learning_curve.html)
- [Dropout paper (Srivastava et al., 2014)](https://jmlr.org/papers/v15/srivastava14a.html)

## Next
→ [009 · Transformers explained](../../3-advanced/009-transformers-explained/)
