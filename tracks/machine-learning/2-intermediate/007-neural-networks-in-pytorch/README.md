# 007 · Neural networks in PyTorch

> Track: `machine-learning` · Level: intermediate · Time: ~30 min

## Why it matters (2 min)
Every modern model (vision, speech, LLMs) is trained with the loop you'll write today; only the model inside it changes. Once you can read `zero_grad / forward / loss / backward / step`, any training script stops being opaque. That matters because the common bugs (forgotten `zero_grad`, softmax applied twice, evaluating in train mode) don't crash. They quietly make the model worse, and only someone who understands the loop will notice.

## Core concepts (8–10 min)

**Tensors** are numpy arrays that can live on a GPU and remember how they were computed. `torch.as_tensor(X, dtype=torch.float32)`; shapes and broadcasting work like lesson 001.

**Autograd.** Mark a tensor with `requires_grad=True`, compute something, call `.backward()`, and every input's `.grad` holds the derivative. It's lesson 002's hand-written gradients, done automatically for any computation:

```python
x = torch.tensor(2.0, requires_grad=True)
(x**3 + 2*x).backward()
x.grad   # tensor(14.)  = 3·2² + 2
```

**nn.Module.** A model is a class: layers in `__init__`, the computation in `forward`. Its `parameters()` are what the optimizer updates.

**Why hidden layers?** A `Linear` layer draws a straight line (lesson 004). Stacking `Linear → ReLU → Linear` lets the network bend the boundary, so it can separate the two "moons" that logistic regression can't.

**The training loop:**

```python
for epoch in range(epochs):
    for xb, yb in batches(X, y):
        optimizer.zero_grad()          # gradients ADD UP by default; clear them
        loss = loss_fn(model(xb), yb)  # forward
        loss.backward()                # backward: fill p.grad
        optimizer.step()               # p -= lr * (something smarter than) p.grad
```

| Detail | Why |
|---|---|
| Output **logits**, no softmax | `CrossEntropyLoss` does a stable log-softmax itself; adding another softmax silently hurts training |
| Mini-batches | cheaper, noisier steps; the noise often helps generalisation |
| `Adam` | per-parameter adaptive step sizes; a forgiving default (`lr=1e-3` to `1e-2`) |
| `model.eval()` + `torch.no_grad()` | turn off dropout/batch-norm training behaviour (lesson 008) and skip the gradient bookkeeping |
| `loss.item()` | a plain float; storing the tensor keeps the whole graph in memory |

## Hands-on (10–15 min)
Implement `exercise/nn.py`:

1. `derivative`: autograd on a scalar function.
2. `to_tensors` and the `MLP` module.
3. `train` (the loop above, with shuffling) and `accuracy`.

The test trains on `make_moons` and checks your MLP beats logistic regression by a clear margin.

```bash
cd tracks/machine-learning
uv run pytest 2-intermediate/007-neural-networks-in-pytorch
```

Bonus: delete `optimizer.zero_grad()` and rerun. Then try `hidden=2`.

## Check yourself
1. What happens if you forget `optimizer.zero_grad()`?
2. Your model ends with `nn.Softmax()` and you train with `CrossEntropyLoss`. It trains, slowly. Why?
3. Training loss reaches 0.001 but test accuracy is 70%. Is the training loop broken?

<details>
<summary>Answers</summary>

1. Gradients from every previous batch accumulate in `.grad`, so each step uses a growing, stale sum. Training becomes erratic or diverges. No error is raised.
2. Softmax gets applied twice (yours plus the one inside the loss). The outputs are squashed into a narrow range and gradients shrink. Output logits and let the loss handle it.
3. Probably not. The model has memorised the training set: overfitting. That's the next lesson.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (tensors, autograd, nn.Module, hidden layers, the training loop, logits, cross-entropy and Adam), each with a drill
- [PyTorch: learn the basics](https://pytorch.org/tutorials/beginner/basics/intro.html)
- [3Blue1Brown: neural networks (videos)](https://www.3blue1brown.com/topics/neural-networks)

## Next
→ [008 · Overfitting and regularization](../008-overfitting-and-regularization/)
