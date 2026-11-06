# Machine learning track (Python)

**Goal:** understand how models learn, how to measure them honestly, and why they fail, from numpy up to transformers.

You won't train frontier models, but you will be the person who can tell whether a model's numbers mean anything, and that judgment doesn't get automated away.

## Setup

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```bash
cd tracks/machine-learning
uv sync
```

This installs numpy, scikit-learn and PyTorch. Torch comes from the CPU-only wheel index (configured in `pyproject.toml`), so there's no multi-GB CUDA download and no GPU needed: every lesson runs in seconds on a laptop.

## Running a lesson

```bash
uv run pytest 1-beginner/001-numpy-for-ml               # your exercise
uv run pytest 1-beginner/001-numpy-for-ml --solution    # the reference solution
```

## Lessons
See the Machine learning section of [ROADMAP.md](../../ROADMAP.md#machine-learning-python).
