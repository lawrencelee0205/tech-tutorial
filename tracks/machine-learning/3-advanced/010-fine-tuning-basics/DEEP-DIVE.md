# 010 · Deep dive: Fine-tuning basics

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small extension of `exercise/finetune.py` you check with `uv run pytest 3-advanced/010-fine-tuning-basics`, usually after adding a test of your own to `test_lesson.py` (use the `m` fixture, as the existing tests do).

Contents:
1. [Transfer learning](#1-transfer-learning)
2. [Freezing and partial fine-tuning](#2-freezing-and-partial-fine-tuning)
3. [LoRA](#3-lora)
4. [Prompt vs RAG vs fine-tune](#4-prompt-vs-rag-vs-fine-tune)

---

## 1. Transfer learning

### Why it works
Pretraining on task A forces the backbone to compute features that explain A's labels. If task B depends on the **same underlying structure**, those features make B easy: B's head only has to learn a simple map from good features to labels, which takes few examples. In `make_tasks` both tasks are built on the same hidden `h = tanh(X @ M)`, so the transfer is close to ideal. Real transfer is weaker the further the tasks are apart.

### Transfer helps most when labels are scarce
The benefit shrinks as your own data grows. In our runs of the exercise setup (`make_tasks(seed=0, n_train=n)`, test accuracy, frozen backbone vs from scratch):

| `n_train` | Transfer | From scratch | Gap |
|---|---|---|---|
| 40 | 0.79 | 0.57 | 0.21 |
| 200 | 0.82 | 0.75 | 0.07 |
| 1000 | 0.85 | 0.84 | 0.01 |

With plenty of labels, a model trained from scratch catches up. The pretrained model still wins on cost and time, which is why fine-tuning is the default even with large datasets.

### Negative transfer
Pretraining isn't magic. If the source task shares nothing useful with yours, the frozen features can be **worse** than random ones, because a frozen backbone cannot unlearn them. Typical real causes: a different input domain (natural photos vs X-rays), a different language, or a tokenizer that splits your data badly (lesson 009).

### The ways to reuse a pretrained model

| Approach | Trains | Use when |
|---|---|---|
| Linear probe (the exercise) | only a new head | very few labels; a quick test of how good the features are |
| Feature extraction + another model | e.g. logistic regression or gradient boosting on frozen features | tabular-style pipelines, fast iteration |
| Partial fine-tune | top layers + head | moderate data, some domain shift |
| Full fine-tune | everything | lots of data or large domain shift, and compute to spare |
| Parameter-efficient (LoRA, adapters) | small added matrices | large models; many tasks sharing one base |

A linear probe is also a cheap diagnostic: if a probe on frozen features is far below a full fine-tune, the features don't capture what your task needs.

**Drill:** add a test that pretrains on **shuffled** task-A labels (`y_a[torch.randperm(len(y_a), generator=torch.Generator().manual_seed(1))]`), then calls `m.fine_tune_head` on task B exactly as `test_transfer_beats_training_from_scratch` does. Assert its test accuracy is below the from-scratch model's. In our run it scored about 0.37 against 0.57: features learned from noise are worse than no pretraining at all.

---

## 2. Freezing and partial fine-tuning

### What freezing saves
For a frozen parameter (`requires_grad=False`), autograd computes no gradient, so there is no `.grad` tensor and no optimizer state for it. With Adam, each trainable weight costs the weight itself plus a gradient plus two moment buffers (lesson 007). Freezing most of a model cuts training memory roughly in proportion. Activations still have to be stored for any layer that sits *above* a trainable one in the backward pass, so freezing the bottom layers saves more than freezing the top.

Note two separate mechanisms:
- `requires_grad=False` stops gradients being computed.
- Passing only some parameters to the optimizer (as `train_classifier` does with `params`) stops updates.

The exercise uses both. Relying on the optimizer list alone still computes, and stores, every gradient.

### Partial fine-tuning
Lower layers learn generic features; higher layers are more task-specific. A common progression: train the head, then unfreeze the top block, then more if the validation score keeps improving. Two habits make it work:

- **Lower learning rates for pretrained weights.** A new head starts random and needs big steps. Pretrained weights are already good, and big steps destroy them. Optimizer **parameter groups** give each set its own rate:

```python
optimizer = torch.optim.Adam([
    {"params": backbone[2].parameters(), "lr": 1e-3},   # pretrained, unfrozen
    {"params": head.parameters(),        "lr": 1e-2},   # new
])
```

- **Train the head first.** With a random head, the first gradients flowing into the backbone are large and noisy. Fitting the head with the backbone frozen, then unfreezing, avoids that.

### Gotchas
- **BatchNorm still updates when frozen.** Its running mean and variance are buffers, not parameters, updated in `train()` mode whatever `requires_grad` says. To truly freeze a BatchNorm layer, put it in `eval()` mode too (and remember that `model.train()` switches it back).
- **More trainable weights isn't automatically better.** With 40 labels, unfreezing the backbone's last layer scored about 0.77 in our run, slightly below the head-only 0.79. Each unfrozen weight is another chance to overfit (lesson 008). Decide on validation data.
- **`freeze` doesn't stick to copies you didn't make.** `fine_tune_head` freezes the backbone object in place. Reuse that backbone for another experiment and it's still frozen. Use `copy.deepcopy(backbone)` per experiment.

**Drill:** add `fine_tune_top(backbone, X, y, n_classes, lr_backbone=1e-3, lr_head=1e-2, epochs=200, seed=0)`: deep-copy the backbone, freeze it, unfreeze only `backbone[2]` (the second `nn.Linear`), add a new head, and train full-batch with the two parameter groups above. Test that `count_trainable` returns `(64·32 + 32) + (32·3 + 3)` = 2179, that `backbone[0].weight` is unchanged while `backbone[2].weight` changed, and that the original backbone you passed in is untouched.

---

## 3. LoRA

### Why low rank is enough
Hu et al. (2021) found that the weight *changes* needed to adapt a pretrained model to a task have a low "intrinsic rank": a small `r` captures most of the useful update. `ΔW = B·A` has rank at most `r`, so it can only push the layer in `r` independent directions, which acts as a strong built-in regularizer.

### The parameter arithmetic
For a layer `W` of shape `(d_out, d_in)`:

| | Trainable weights | 4096 × 4096 layer, r = 8 |
|---|---|---|
| Full fine-tune | `d_out · d_in` | 16,777,216 |
| LoRA | `r · (d_in + d_out)` | 65,536 (0.39%) |

Memory during training drops because gradients and Adam state exist only for `A` and `B`. The frozen weights still have to be in memory, and so do the activations for the backward pass. **QLoRA** (Dettmers et al., 2023) stores the frozen base in 4 bits to shrink that too, which is what makes fine-tuning a 7B model on a single consumer GPU feasible.

### The details

| Choice | Typical | Why |
|---|---|---|
| Initialisation | `A` random, `B = 0` | starts as an exact no-op (Check yourself, question 1) |
| Scale `α / r` | α often 2r or a fixed 16 | changing `r` doesn't force you to retune the learning rate as much |
| Rank `r` | 4 to 64 | higher for bigger behaviour changes; returns diminish quickly |
| Which layers | attention Q and V in the paper; all linear layers is common now | more layers adapted, more capacity |
| Learning rate | higher than for full fine-tuning (around 1e-4 to 1e-3 for LLMs) | the adapter starts at zero and has few weights |

In Hugging Face PEFT these are `LoraConfig(r=..., lora_alpha=..., target_modules=[...], lora_dropout=...)`.

### Merge, unmerge, swap
`merged_weight` computes `W + scale · B·A`. After merging, the layer is an ordinary `nn.Linear`: no extra latency. Keeping the adapter separate instead lets one copy of the base serve many adapters, swapping or batching them per request (one per customer or task), at a small cost per call. Adapters are small files, megabytes rather than gigabytes.

### Gotchas
- **Merging into a quantised base** loses precision. Merge into the full-precision weights.
- **Frozen doesn't mean safe from forgetting.** LoRA forgets less than a full fine-tune because the update is low-rank and small, but it changes the layer's outputs for every input, so it still forgets some (section 4's drill measures it).
- **Training only the adapter needs the right parameter list.** Pass `[p for p in model.parameters() if p.requires_grad]`, as `test_lora_starts_as_identity_and_trains_few_weights` does.

**Drill:** add a `to_linear()` method to `LoRALinear` that returns a new plain `nn.Linear(in_features, out_features)` whose weight is `merged_weight()` and whose bias is a copy of `base.bias` (fill both inside `torch.no_grad()`). In a test, train a `LoRALinear` as the existing LoRA test does, then assert `torch.allclose(lora.to_linear()(x), lora(x), atol=1e-5)`, that the result has no `A` attribute, and that `torch.linalg.matrix_rank(lora.B @ lora.A)` is at most 4.

---

## 4. Prompt vs RAG vs fine-tune

### What each one changes

| | Prompting | RAG | Fine-tuning |
|---|---|---|---|
| Changes | the input | the input, with retrieved text | the weights |
| Teaches new facts | only those in the prompt | yes, and they can be updated by re-indexing | poorly and unreliably |
| Teaches style, format, behaviour | partly, through instructions and examples | no | yes |
| Data you need | a few examples | the documents | hundreds to thousands of good labelled examples |
| Time to change | minutes | re-index | retrain and re-evaluate |
| Cost per request | grows with prompt length | retrieval + longer prompts | shorter prompts; maybe a smaller model |
| Can cite sources | no | yes | no |

They combine. A fine-tuned model can still use RAG. Fine-tuning a small model to follow your format reliably, then feeding it retrieved facts, is a common production design.

### The economics
Fine-tuning has up-front costs (collecting and cleaning examples, training runs, evaluation) and running costs (hosting or a provider's fine-tuned-model pricing, retraining when the base model is upgraded). It pays off when volume is high: if a fine-tuned small model replaces a long few-shot prompt on a large model, the per-request saving times the request volume has to beat those costs. At low volume, prompting nearly always wins.

### Evaluation decides, not intuition
The README's rule ("fine-tune only when an eval set shows the first two plateaued") needs two eval sets:

1. **Task eval**: examples of the new task, held out from training. Measures what you gained.
2. **Regression eval**: examples of things the model already did well. Measures what you broke.

Catastrophic forgetting (Check yourself, question 3) only shows up in the second. In our run of the setup below, a full fine-tune on 40 task-B examples dropped task-A accuracy from 0.99 to 0.72. The frozen-backbone version kept it at exactly 0.99, and a LoRA adapter on the last backbone layer kept it at about 0.83.

### Data quality beats data quantity
A few hundred clean, consistent examples usually beat thousands of noisy ones, because the model learns the noise too. Label disagreements, inconsistent formats and examples that leak test answers are the usual problems. Deduplicate, and check the train/eval split the same way as lesson 003.

**Drill:** add a forgetting test. Build `model_a = nn.Sequential(m.build_backbone(), nn.Linear(32, 10))` with `torch.manual_seed(0)`, train it on task A with `m.train_classifier(model_a, model_a.parameters(), X_a, y_a, 20)`, and record its task-A accuracy. Then (1) **full** fine-tune a `copy.deepcopy` of the backbone with a new 3-class head on task B (all parameters, `epochs=200`, `batch_size=len(X_tr)`), and (2) run `m.fine_tune_head` on another deep copy. Re-attach the original task-A head (`model_a[1]`) to each backbone and assert that task-A accuracy dropped by more than 0.1 after the full fine-tune and didn't change at all after the head-only one.

---

## Further reading
- [Hu et al., LoRA: Low-Rank Adaptation of Large Language Models (2021)](https://arxiv.org/abs/2106.09685)
- [Dettmers et al., QLoRA: Efficient Finetuning of Quantized LLMs (2023)](https://arxiv.org/abs/2305.14314)
- [Hugging Face PEFT documentation](https://huggingface.co/docs/peft/index)
- [PyTorch: Transfer learning tutorial](https://pytorch.org/tutorials/beginner/transfer_learning_tutorial.html)
- [PyTorch: `torch.optim` (per-parameter options)](https://pytorch.org/docs/stable/optim.html)
- [Yosinski et al., How transferable are features in deep neural networks? (2014)](https://arxiv.org/abs/1411.1792)

Back to [the lesson](README.md).
