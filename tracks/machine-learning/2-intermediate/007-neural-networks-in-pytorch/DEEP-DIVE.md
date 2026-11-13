# 007 · Deep dive: Neural networks in PyTorch

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small extension of `exercise/nn.py` you check with `uv run pytest 2-intermediate/007-neural-networks-in-pytorch`, usually after adding a test of your own to `test_lesson.py` (use the `m` fixture, as the existing tests do).

Contents:
1. [Tensors](#1-tensors)
2. [Autograd](#2-autograd)
3. [nn.Module](#3-nnmodule)
4. [Why hidden layers](#4-why-hidden-layers)
5. [The training loop](#5-the-training-loop)
6. [Logits, cross-entropy and Adam](#6-logits-cross-entropy-and-adam)

---

## 1. Tensors

### Three ways in from numpy

| Call | Copies? | Notes |
|---|---|---|
| `torch.tensor(a)` | always | safest; the result never aliases `a` |
| `torch.from_numpy(a)` | never | shares memory: writing to `a` changes the tensor, and the reverse |
| `torch.as_tensor(a, dtype=...)` | only if needed | shares memory when dtype and device already match, copies otherwise |

In `to_tensors`, numpy's default `float64` features become `float32`, so `as_tensor` copies. Labels are usually `int64` already, so they may share memory with the numpy array. That's fine as long as nobody mutates the array later. When in doubt, `torch.tensor` is the no-surprises choice.

### dtype matters more than in numpy

| Use | dtype | Why |
|---|---|---|
| Features, weights | `float32` | the default for `nn.Linear` weights; mixing `float64` input with `float32` weights raises a dtype error |
| Class labels for `CrossEntropyLoss` | `int64` (`torch.long`) | they are indices, not numbers |
| Gradient checks | `float64` | finite differences need the precision (that's why `derivative` uses it) |
| Masks | `bool` | for indexing and `torch.where` |

### Device
A tensor lives on one device (`"cpu"`, `"cuda"`, `"mps"`). Operations need all operands on the same device, and the model's parameters must be on the same device as its input:

```python
device = "cuda" if torch.cuda.is_available() else "cpu"
model = model.to(device)          # moves parameters in place, returns the module
xb = xb.to(device)                # tensors: .to returns a NEW tensor, so reassign
```

Moving data between CPU and GPU is slow. Move the whole dataset once if it fits, not each batch.

### Views, shapes and the broadcasting trap
`x.view(n, -1)` needs contiguous memory and shares storage; `x.reshape(n, -1)` copies only when it must. Indexing with a tensor of indices (`X[idx]`, as in the training loop) always copies.

The classic shape bug: a model outputs `(n, 1)` and the target is `(n,)`. Broadcasting turns their difference into `(n, n)`:

```python
torch.zeros(5, 1).sub(torch.ones(5)).shape   # torch.Size([5, 5]), not (5,)
```

`nn.MSELoss` warns about it ("Using a target size ... that is different to the input size"), but the loss still runs and is wrong. Read warnings, and assert shapes in tests.

**Drill:** add a test that calls `m.to_tensors` on a numpy `float32` feature array and an `int64` label array, then mutates the numpy arrays and asserts the tensors did *not* change. With `as_tensor` it fails for any input whose dtype already matches. Change `to_tensors` so the test passes (and the existing tests still pass), and decide whether you really want the copy.

---

## 2. Autograd

### The graph
Every operation on a tensor with `requires_grad=True` records a node in a graph (`y.grad_fn` shows the last one). `backward()` walks that graph from the output back to the **leaf** tensors (the ones you created, like parameters) and adds `∂output/∂leaf` into each leaf's `.grad`. The graph is built fresh on every forward pass and freed after `backward()`, which is why Python control flow (ifs, loops) inside `forward` just works.

### Gradients accumulate
`backward()` *adds* to `.grad`; it never overwrites:

```python
x = torch.tensor(2.0, requires_grad=True)
(x**2).backward()
(x**2).backward()
x.grad      # tensor(8.): 4 + 4
```

That is why the loop calls `optimizer.zero_grad()`. It's also a feature: to simulate a batch 4 times bigger than memory allows, call `backward()` on 4 small batches (each loss divided by 4) and step once. That is called gradient accumulation.

### Rules you will meet

| Situation | What happens | Fix |
|---|---|---|
| `y.backward()` on a non-scalar `y` | error: grad can be implicitly created only for scalar outputs | reduce first (`y.sum()`), or pass `gradient=` |
| Second `backward()` through the same graph | error: the graph was freed | `retain_graph=True`, or recompute the forward pass |
| Need a value without its history | `.detach()` returns a tensor sharing data but not the graph | use for logging, targets, plotting |
| Evaluation / inference | `with torch.no_grad():` records nothing | `torch.inference_mode()` is a stricter, slightly faster variant |
| `.grad` of a non-leaf | `None` (with a warning) | call `t.retain_grad()` before `backward()` |
| In-place op on a tensor autograd saved | error at `backward()` time | use the out-of-place version (`x = x + 1` not `x += 1`) |

### Gradients of gradients
`torch.autograd.grad` returns gradients instead of accumulating them, and with `create_graph=True` the result is itself differentiable:

```python
t = torch.tensor(2.0, dtype=torch.float64, requires_grad=True)
(g,) = torch.autograd.grad(t**3, t, create_graph=True)   # 3t² = 12, still in the graph
(g2,) = torch.autograd.grad(g, t)                         # 6t = 12
```

### Checking a gradient you wrote by hand
`torch.autograd.gradcheck(fn, inputs)` compares autograd's answer with finite differences. Inputs must be `float64` with `requires_grad=True`. Use it when you write a custom `torch.autograd.Function`.

**Drill:** add `second_derivative(f, x: float) -> float` to `exercise/nn.py` using `torch.autograd.grad` with `create_graph=True`. Test it: `x**3 + 2*x` at 2.0 gives 12.0, and `torch.sin` at 0.0 gives 0.0.

---

## 3. nn.Module

### What `nn.Module` does for you
Assigning an `nn.Module` or `nn.Parameter` as an attribute in `__init__` **registers** it. Registration is what makes these work:

- `model.parameters()` / `named_parameters()`: what the optimizer updates.
- `model.to(device)`: moves every registered tensor.
- `model.state_dict()` / `load_state_dict()`: saving and loading.
- `model.train()` / `model.eval()`: sets the `training` flag on every submodule.

### The plain-list trap
```python
class Bad(nn.Module):
    def __init__(self):
        super().__init__()
        self.layers = [nn.Linear(2, 2), nn.Linear(2, 2)]       # plain list: NOT registered

class Good(nn.Module):
    def __init__(self):
        super().__init__()
        self.layers = nn.ModuleList([nn.Linear(2, 2), nn.Linear(2, 2)])
```

`Bad().parameters()` is empty. The optimizer gets nothing to update, training "runs", and the loss never moves. Use `nn.ModuleList` / `nn.ModuleDict`, or `nn.Sequential` when the layers run in order. Plain tensors that should move with the model but not be trained go in `self.register_buffer(...)`.

### Saving: weights, not objects
```python
torch.save(model.state_dict(), "mlp.pt")                    # a dict of tensors
model = MLP(in_dim=2, hidden=32, n_classes=2)               # rebuild the architecture in code
model.load_state_dict(torch.load("mlp.pt", weights_only=True))
```

`torch.save(model)` pickles the whole object, ties the file to your class's import path, and loading it runs arbitrary code. `weights_only=True` restricts unpickling to tensors and plain containers; it became the default for `torch.load` in PyTorch 2.6.

### Initialisation
`nn.Linear` initialises weights uniformly in about `±1/√in_features` (and the bias the same way), so activations keep a sensible scale at the start. You rarely need to change it for small MLPs. If you do, `torch.nn.init` has `kaiming_normal_` (for ReLU nets) and `xavier_uniform_` (for tanh/sigmoid).

### Counting parameters
`nn.Linear(a, b)` has `a·b + b` parameters. `test_mlp_shapes` checks exactly this sum over the three layers.

**Drill:** give `MLP` a keyword `n_layers: int = 2` (the number of hidden layers). Build the layers in a Python list and pass them to `nn.Sequential(*layers)`. Add a test that `MLP(2, 16, 3, n_layers=4)` has `(2·16+16) + 3·(16·16+16) + (16·3+3)` parameters, and that the default still matches `test_mlp_shapes`.

---

## 4. Why hidden layers

### Stacked linear layers collapse
Two linear layers with nothing in between are one linear layer:

```
W2·(W1·x + b1) + b2  =  (W2·W1)·x + (W2·b1 + b2)  =  W·x + b
```

However many you stack, the decision boundary stays a straight line (a hyperplane). The non-linearity between them is what adds power.

### What ReLU buys
`ReLU(z) = max(0, z)`. Each hidden unit is a hinge: flat on one side of a line, rising on the other. A sum of hinges is a piecewise-linear function, so the network's boundary is made of many straight segments, enough to trace the two moons. More units means more segments. The universal approximation theorem (Cybenko 1989, Hornik 1991) says one wide enough hidden layer can approximate any continuous function on a bounded region. It says nothing about how to *find* those weights, or how many units it takes; depth often gets the same flexibility with far fewer parameters.

### Common activations

| Activation | Formula | Notes |
|---|---|---|
| ReLU | `max(0, z)` | default for MLPs and CNNs; cheap; units can "die" (always 0, so zero gradient) |
| LeakyReLU | `z` if `z > 0` else `0.01·z` | small slope keeps dead units trainable |
| GELU | `z·Φ(z)`, Φ = standard normal CDF | smooth; the standard choice inside transformers (lesson 009) |
| tanh | `(eᶻ − e⁻ᶻ)/(eᶻ + e⁻ᶻ)` | zero-centred, saturates at ±1, so gradients vanish in deep stacks |
| sigmoid | `1/(1 + e⁻ᶻ)` | for a probability output, rarely inside a network |

### Width and depth trade-offs
- Too narrow (`hidden=2` in the bonus) and the network can't bend the boundary enough: underfitting.
- Wider and deeper means more capacity and more risk of memorising noise (lesson 008).
- Deeper nets are harder to train (vanishing gradients). Residual connections and normalisation layers exist to fix that, and every transformer uses both.

**Drill:** add `activation: type[nn.Module] = nn.ReLU` to `MLP` and use `activation()` in place of each `nn.ReLU()`. Add a test that trains `MLP(2, 32, 2, activation=nn.Identity)` with the same settings as `test_mlp_beats_a_straight_line` and asserts its test accuracy is within 0.02 of `LogisticRegression`'s (both are linear models; in our run they scored 0.89 and 0.895).

---

## 5. The training loop

### One step, line by line

| Line | Does | If you forget it |
|---|---|---|
| `optimizer.zero_grad()` | clears `.grad` (sets it to `None` by default since PyTorch 2.0) | gradients from every past batch pile up |
| `loss = loss_fn(model(xb), yb)` | forward pass, builds the graph | |
| `loss.backward()` | fills `p.grad` for each parameter | `step()` uses stale or no gradients |
| `optimizer.step()` | updates parameters from `.grad` | nothing learns |

`zero_grad()` can go anywhere before `backward()`. Putting it first is a habit, not a rule.

### Epochs, batches, shuffling
An epoch is one pass over the data. Shuffling each epoch (`torch.randperm`) matters: if the data is sorted by class, unshuffled batches each contain one class and the model swings back and forth. The last batch may be smaller; weighting by `len(idx)` when averaging the loss, as the exercise does, keeps the epoch mean honest.

The standard library tools do the same as the hand loop:

```python
from torch.utils.data import DataLoader, TensorDataset

loader = DataLoader(TensorDataset(X, y), batch_size=64, shuffle=True)
for xb, yb in loader:
    ...
```

`DataLoader` adds parallel loading (`num_workers`), pinned memory for GPU copies, and `drop_last`. For in-memory tensors of a few thousand rows the manual version is just as good.

### Train mode vs eval mode
`model.train()` and `model.eval()` only flip a flag. They don't stop gradients. Layers that read the flag: `Dropout` (on only in train) and `BatchNorm` (batch statistics in train, running averages in eval). `torch.no_grad()` is the separate switch that stops graph building. In evaluation you want both.

A subtle bug: `accuracy` calls `model.eval()` and never switches back. If the caller then trains more, dropout stays off. Production loops often evaluate every epoch, so this matters.

### Reproducibility
`torch.manual_seed` seeds the CPU and CUDA generators. Full determinism on GPU also needs `torch.use_deterministic_algorithms(True)` and, for some CUDA ops, an environment variable; it costs speed. Expect small run-to-run differences on GPU otherwise.

### Cheap safety nets
- Log `loss.item()` (a float), never the tensor, or each stored loss keeps its graph alive.
- `torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)` between `backward()` and `step()` caps exploding gradients.
- If the loss becomes `nan`, stop: check the learning rate, the input scaling, and any `log` or division in a custom loss.

**Drill:** make `accuracy` leave the model in the mode it found it: remember `was_training = model.training`, and call `model.train(was_training)` before returning. Add a test: `model.train(); m.accuracy(model, X, y); assert model.training`, and the mirror case with `model.eval()`.

---

## 6. Logits, cross-entropy and Adam

### Cross-entropy, precisely
For one example with logits `z` (one per class) and true class `y`:

```
softmax(z)_k = exp(z_k) / Σ_j exp(z_j)
loss         = −log softmax(z)_y  =  −z_y + log Σ_j exp(z_j)
```

`nn.CrossEntropyLoss` computes the right-hand form with a stable log-sum-exp (subtract `max(z)` first), and averages over the batch by default. Its gradient with respect to the logits is beautifully simple:

```
∂loss/∂z = softmax(z) − onehot(y)        (divided by the batch size with reduction="mean")
```

The error signal is "predicted probability minus truth". It is never stuck near zero while the prediction is wrong.

### Why a softmax before the loss hurts
With `nn.Softmax` at the end of the model, the loss sees probabilities in `[0, 1]` as if they were logits. The best it can reach is a mild preference: the loss can't get near 0, and gradients through the extra softmax are small. In our run on the moons task (60 epochs), the final training loss was about 0.32 with the extra softmax versus 0.01 without. Accuracy was still high here because the task is easy; on harder tasks it costs accuracy too.

Related options: `CrossEntropyLoss(label_smoothing=0.1)` softens one-hot targets, and `weight=` rebalances classes. For binary problems with one output logit, use `nn.BCEWithLogitsLoss`, which also takes logits.

### Adam, precisely
With gradient `g` at step `t` and defaults `β1 = 0.9`, `β2 = 0.999`, `ε = 1e-8`:

```
m = β1·m + (1 − β1)·g            # running mean of gradients (momentum)
v = β2·v + (1 − β2)·g²           # running mean of squared gradients
m̂ = m / (1 − β1ᵗ),  v̂ = v / (1 − β2ᵗ)     # bias correction for the zero start
θ = θ − lr · m̂ / (√v̂ + ε)
```

Each parameter's step is roughly `lr` in size regardless of its gradient's scale, which is why Adam forgives poorly scaled problems.

| Optimizer | Typical lr | When |
|---|---|---|
| `SGD(momentum=0.9)` | 0.01 to 0.1 | well-tuned vision recipes; often generalises a bit better |
| `Adam` | 1e-4 to 1e-2 | the forgiving default for small nets |
| `AdamW` | same as Adam | Adam with decoupled weight decay (lesson 008); default `weight_decay=0.01` |

The optimizer has state (`m` and `v` per parameter, so twice the parameter memory). Save `optimizer.state_dict()` together with the model if you want to resume training.

**Drill:** add a test that checks the gradient formula above with your `MLP`: make a batch `xb` of 4 rows, compute `z = model(xb).detach().requires_grad_()`, call `nn.CrossEntropyLoss()(z, yb).backward()`, and assert `torch.allclose(z.grad, (torch.softmax(z, 1) - nn.functional.one_hot(yb, n_classes)) / 4)`. Then append `nn.Softmax(dim=1)` to a model, train it with `m.train` exactly like `test_mlp_beats_a_straight_line`, and assert its last loss is far above the normal model's.

---

## Further reading
- [PyTorch: Autograd mechanics](https://pytorch.org/docs/stable/notes/autograd.html)
- [PyTorch: `torch.nn.CrossEntropyLoss`](https://pytorch.org/docs/stable/generated/torch.nn.CrossEntropyLoss.html)
- [PyTorch: `torch.optim`](https://pytorch.org/docs/stable/optim.html)
- [PyTorch: Saving and loading models](https://pytorch.org/tutorials/beginner/saving_loading_models.html)
- [Kingma and Ba, Adam: A Method for Stochastic Optimization (2014)](https://arxiv.org/abs/1412.6980)

Back to [the lesson](README.md).
