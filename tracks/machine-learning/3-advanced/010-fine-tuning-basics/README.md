# 010 · Fine-tuning basics

> Track: `machine-learning` · Level: advanced · Time: ~30 min

## Why it matters (2 min)
You will almost never train a large model from scratch; you'll adapt one somebody else trained. The expensive decision isn't *how* to fine-tune, it's *whether* to: prompting, retrieval (RAG) and fine-tuning solve different problems, and teams regularly burn weeks fine-tuning when the real issue was missing knowledge, or stuff a prompt with examples when a cheap adapter would have been better. Today you'll see in miniature why transfer works, then build the intuition for that choice.

## Core concepts (8–10 min)

**Transfer learning.** A network trained on a big task learns general-purpose features in its early layers ("backbone"); only the last layer ("head") is task-specific. For a new task with few labels: keep the backbone, train a new head.

```
pretraining:  X ──[ backbone ]──[ head A: 10 classes ]   lots of labels
fine-tuning:  X ──[ backbone ❄ ]──[ head B: 3 classes ]  40 labels, only the head trains
```

In the exercise, a 40-example task trained from scratch reaches ~57% accuracy; the same 40 examples on top of a pretrained, frozen backbone reach ~79%. The backbone already learned the shared structure from task A.

**Freezing** = `requires_grad = False`: no gradients, no updates, less memory. Options, from cheapest to most expensive: train only the head → unfreeze the top layers too → full fine-tune (all weights; the most capacity, and the highest risk of overfitting and of "catastrophic forgetting").

**LoRA (Low-Rank Adaptation).** Full fine-tuning a 7B-parameter model means storing gradients and optimizer state for 7B weights, plus a full 14 GB copy per task. LoRA freezes each weight matrix `W` (d_out × d_in) and learns a small update `ΔW = B·A` with rank r ≪ d:

```
y = W·x + (B·A)·x · (α/r)        A: r × d_in (random)   B: d_out × r (zeros → starts as a no-op)
```

For a 4096×4096 layer with r = 8: 65k trainable weights instead of 16.8M (0.4%). Adapters are megabytes, you can keep one per customer or task, and `W + B·A` can be merged back into a plain matrix so serving costs nothing extra.

**Prompt vs RAG vs fine-tune:**

| Problem | Reach for | Why |
|---|---|---|
| Model can do it, needs instructions/format | **Prompting** (+ few-shot examples) | fastest to iterate, no training data |
| Model lacks *knowledge*: your docs, fresh or private facts | **RAG** (retrieve, then put in context) | update by re-indexing; cite sources; fine-tuning is bad at teaching facts |
| Consistent style/format/behaviour, a narrow task at high volume, smaller/cheaper model, latency | **Fine-tuning** (LoRA first) | bakes behaviour in; shorter prompts |

Order of attack: prompt → add RAG if knowledge is missing → fine-tune only when you have an eval set showing the first two plateaued, and a few hundred+ good examples.

## Hands-on (10–15 min)
In `exercise/finetune.py`, the top half (data, backbone, pretraining loop) is given. Implement:

1. `freeze` and `count_trainable`.
2. `fine_tune_head`: frozen backbone + new head, train only the head.
3. `LoRALinear`: frozen base layer + trainable `A`, `B`; plus `merged_weight`.

```bash
cd tracks/machine-learning
uv run pytest 3-advanced/010-fine-tuning-basics
```

## Check yourself
1. Why is LoRA's `B` initialised to zeros rather than random values?
2. A support bot gives wrong answers about this month's pricing. Fine-tune or RAG?
3. You fine-tuned on 300 examples and validation accuracy on *other* tasks the model used to handle dropped. What happened?

<details>
<summary>Answers</summary>

1. So `B·A = 0` at the start: the wrapped model behaves exactly like the pretrained one, and training moves away from it gradually. Random `B` would inject noise into a model that already works.
2. RAG. It's a knowledge problem, and the facts change monthly. Fine-tuning would need re-training each time and still tends to hallucinate details; retrieval puts the current price list in the context.
3. Catastrophic forgetting: updating shared weights for the new task overwrote what they encoded for old ones. Mitigations: freeze more / use LoRA, lower learning rate, fewer epochs, mix in some general data, and evaluate on a broad regression set, not just the new task.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (transfer learning, freezing, LoRA, prompt vs RAG vs fine-tune), each with a drill
- [LoRA paper (Hu et al., 2021)](https://arxiv.org/abs/2106.09685)
- [Hugging Face PEFT docs](https://huggingface.co/docs/peft/index)
- [PyTorch: transfer learning tutorial](https://pytorch.org/tutorials/beginner/transfer_learning_tutorial.html)

## Next
→ [011 · Deploying a model](../011-deploying-a-model/)
