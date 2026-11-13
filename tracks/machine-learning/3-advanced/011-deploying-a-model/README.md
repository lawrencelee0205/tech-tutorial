# 011 · Deploying a model

> Track: `machine-learning` · Level: advanced · Time: ~30 min

## Why it matters (2 min)
A model in a notebook earns nothing. Shipping one is mostly backend engineering, which is your home turf: artifacts, contracts, versioning, input validation, latency budgets. The ML-specific failures are sneaky because nothing crashes: preprocessing that differs between training and serving, columns fed in the wrong order, a library upgrade that changes how a pickle loads. You'll get confident-looking wrong answers, and only careful interface design catches them.

## Core concepts (8–10 min)

**Ship the pipeline, not the model.** The scaler/encoder/imputer are part of the model (lesson 006). Serialize the *whole* fitted pipeline as one object, so serving can't re-implement preprocessing slightly differently. This "training/serving skew" is the #1 deployment bug.

**An artifact = weights + metadata.**

```
models/churn/2026-11-01.1/
  model.joblib     # fitted pipeline (pickle-based)
  metadata.json    # version, library versions, input schema, eval metrics, threshold
```

- **Version** every artifact and return the version with every prediction, so a weird prediction can be traced back to the exact model.
- **Pin library versions.** Pickles are only reliable in the version that wrote them. Refuse to load on mismatch: crash at startup, not silently in production.
- **Security:** unpickling runs arbitrary code. Only load artifacts from your own trusted storage. (Formats like ONNX or `safetensors` avoid this for weights.)
- The **threshold** (lesson 004) is a business decision; keep it in config/metadata so it can change without retraining.

**Validate at the boundary.** Models don't reject garbage; they extrapolate from it. `tenure_months = -5`, `"3"` instead of `3`, `True` (which Python happily treats as `1`), `NaN`, a typo'd field name: every one produces a number. Validate types, ranges and unknown fields; return *all* errors (HTTP 422), and build the feature vector in the **schema's order**, never the client's dict order.

**Batch vs online.**

| | Batch | Online |
|---|---|---|
| When | nightly scores for all customers | a user is waiting on a request |
| Shape | one vectorised call over millions of rows | one row per call |
| Cares about | throughput, cost | p95/p99 **latency** |
| Typical home | scheduled job writing to a table | service behind an API |

For small models, per-call overhead (validation, Python, framework) dwarfs the actual math, so batching is often 10–100× more efficient. Online services micro-batch for the same reason. Measure percentiles, not averages.

## Hands-on (10–15 min)
In `exercise/deploy.py` the schema, error type and training are given. Implement:

1. `save_model` / `load_model` (with the library-version guard).
2. `validate`: every check in the docstring.
3. `ModelService._to_matrix`, `predict_batch`, `predict`.

```bash
cd tracks/machine-learning
uv run pytest 3-advanced/011-deploying-a-model
```

The service has no HTTP on purpose: wrapping `ModelService.predict` in FastAPI or Flask is ten lines once the interface is right.

## Check yourself
1. Offline AUC was 0.85; in production predictions look random. The model file is identical. Where do you look first?
2. Why return `model_version` in every response?
3. Your fraud model must answer within 50 ms per card swipe, and you also need daily risk scores for 10M accounts. One deployment or two?

<details>
<summary>Answers</summary>

1. Training/serving skew: is the serving code building features the same way (same preprocessing, same column order, same units, same handling of missing values)? Log a sample of live feature vectors and compare them with training rows.
2. So every prediction (and every complaint about one) can be tied to an exact artifact, for debugging, rollbacks and A/B comparisons between versions.
3. Two consumers of the same artifact: an online service tuned for p99 latency, and a batch job tuned for throughput and cost. Same model file and version, different serving paths.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (shipping the pipeline, artifacts and metadata, validating at the boundary, batch vs online), each with a drill
- [scikit-learn: model persistence (and its security caveats)](https://scikit-learn.org/stable/model_persistence.html)
- [Google: Rules of ML (training-serving skew)](https://developers.google.com/machine-learning/guides/rules-of-ml)

## Next
→ [012 · Monitoring and drift](../012-monitoring-and-drift/)
