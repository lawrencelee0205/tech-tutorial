# AI engineering track (Python)

**Goal:** build, evaluate and run LLM-powered features the way you'd run any other production system: measured, tested, cost-aware.

Using AI tools is easy to pick up. Knowing how to design around a model (context, cost, failure modes, evals, guardrails) is the part that stays valuable.

## Setup

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```bash
cd tracks/ai-engineering
uv sync
cp ../../.env.example ../../.env   # then add ANTHROPIC_API_KEY (optional)
```

The exercises are tested **offline** with fake clients, so you don't need an API key to pass them. A key only lets you run the "try it live" step.

## Running a lesson

```bash
uv run pytest 1-beginner/001-first-llm-api-call               # your exercise
uv run pytest 1-beginner/001-first-llm-api-call --solution    # the reference solution
```

## Lessons
See the AI engineering section of [ROADMAP.md](../../ROADMAP.md#ai-engineering-python).

Defaults used in this track: the official `anthropic` Python SDK and the model `claude-opus-5-5`.
