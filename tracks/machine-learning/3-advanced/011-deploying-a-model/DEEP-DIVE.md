# 011 · Deep dive: Deploying a model

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small extension of `exercise/deploy.py` you check with `uv run pytest 3-advanced/011-deploying-a-model`, usually after adding a test of your own to `test_lesson.py` (use the `m` and `save_artifact` fixtures, as the existing tests do).

Contents:
1. [Ship the pipeline, not the model](#1-ship-the-pipeline-not-the-model)
2. [Artifacts: weights plus metadata](#2-artifacts-weights-plus-metadata)
3. [Validating at the boundary](#3-validating-at-the-boundary)
4. [Batch vs online serving](#4-batch-vs-online-serving)

---

## 1. Ship the pipeline, not the model

### Where training/serving skew comes from
Skew means the features the model sees in production are computed differently from the features it was trained on. Nothing crashes; the predictions are just wrong. The usual sources:

| Source | Example |
|---|---|
| Re-implemented preprocessing | training used `StandardScaler`; the service hand-codes `(x - mean) / std` with last quarter's statistics |
| Column order | the service builds the vector from the request's key order |
| Units and encodings | spend in cents in the warehouse, in euros in the API; dates in UTC vs local time |
| Missing values | training imputed the median; serving sends 0 |
| Time travel | a training feature such as "tickets in the last 30 days" was computed with data from *after* the prediction date, which isn't available live |
| Library versions | a different version changes a default or a tokenizer |

Putting every data-dependent step inside one fitted `Pipeline` removes the first and fourth sources: there is only one implementation, and it travels with the weights. The others need the contract and checks in sections 2 and 3.

### Not everything fits in the pipeline
Some features come from elsewhere at request time: a customer's history from a database, an aggregate from a stream. Then the *feature computation* is shared code, and the risk moves there. Teams handle it by:
- computing features with the same code path offline and online (one function, two callers), or
- a feature store that serves the same stored values to training and serving, with point-in-time-correct lookups for training.

### Detecting skew
- **Log what the model actually saw**: the final feature vector, not just the raw request. Then compare live distributions with training (lesson 012).
- **Golden examples**: a few inputs with known outputs, saved with the artifact and checked when the service starts. If the serving environment computes anything differently, startup fails instead of production quietly degrading.
- **Shadow mode**: run a new model on live traffic without acting on its answers, and compare.

**Drill:** extend `save_model` with an `examples: list[dict] | None = None` argument. When given, store in `metadata.json` a list of `{"payload": ..., "churn_probability": ...}` computed with the model. Build the payloads the same way `test_batch_matches_online_and_is_faster` does, from the first 3 rows of `X`. In `ModelService.__init__`, run `predict_batch` on the stored payloads and raise `RuntimeError` if any probability differs from the stored one by more than `1e-9`. Test that a normal save loads fine, and that editing one stored probability in `metadata.json` makes `m.ModelService(directory)` raise.

---

## 2. Artifacts: weights plus metadata

### What goes in the metadata

| Field | Why |
|---|---|
| `version` | ties every prediction to an exact artifact |
| Library versions (`sklearn`, `numpy`, Python) | pickles depend on them |
| Input schema | the contract the service validates against |
| Eval metrics, and on which data | so a rollout can be compared with what was promised |
| Threshold | a business choice, changeable without retraining |
| Training data reference (snapshot ID, date range) and code commit | reproducing or auditing the model later |
| Checksum of the weights file | detects truncated or tampered files |

Treat a published version as **immutable**. If something changes, it's a new version. "Latest" is a pointer that moves (a config value, a registry alias), never a file that gets overwritten. That makes rollback a pointer change. Model registries such as MLflow's formalise this.

### Pickle: convenient, version-bound, unsafe
`joblib.dump` uses pickle (with efficient handling of numpy arrays). Pickle stores *how to rebuild an object*, which ties it to the class definitions of the library that wrote it:

- **Versions.** Loading a model from another scikit-learn version may work, fail, or work with subtly different behaviour. Since scikit-learn 1.3, unpickling an estimator saved with a different version emits `sklearn.exceptions.InconsistentVersionWarning`. The exercise goes further and refuses to load, which is the safer production default. Pin exact versions in the serving image (`uv.lock` does this for this track).
- **Security.** Unpickling can execute arbitrary code. Never load a pickle from a user upload, a public bucket or a URL you don't control. A checksum doesn't fix this; it only proves the file is the one you saved.

### Alternatives

| Format | For | Notes |
|---|---|---|
| joblib / pickle | scikit-learn, any Python object | version-bound; trusted sources only |
| `skops.io` | scikit-learn | loading refuses types you haven't marked as trusted |
| ONNX | scikit-learn (via `skl2onnx`), PyTorch | a portable graph; served by ONNX Runtime without Python training libraries |
| `safetensors` | tensors (PyTorch, Hugging Face) | pure data, no code execution; the architecture comes from your code |
| `torch.save(state_dict)` + `torch.load(weights_only=True)` | PyTorch | lesson 007: weights only, restricted unpickling |

### Atomic publishing
Write the artifact to a temporary directory, then rename it into place. A rename within one filesystem is atomic, so a service that starts mid-upload never reads half a model. Object stores don't rename atomically; write the files first and the "this version is ready" marker (or the registry entry) last.

**Drill:** add a `"sha256"` field to the metadata, computed with `hashlib.sha256((directory / "model.joblib").read_bytes()).hexdigest()` after the dump. In `load_model`, recompute it before `joblib.load` and raise `RuntimeError` on mismatch. Test that a normal round trip still works and that appending one byte to `model.joblib` (`open(path, "ab").write(b"\0")`) makes `m.load_model` raise `RuntimeError`.

---

## 3. Validating at the boundary

### Why the model can't do it
A model is a function from numbers to numbers. It has no notion of "invalid": `tenure_months = -5` gives a probability, and so does `9999`. Only the service knows the contract, so the service must enforce it before the model sees anything.

### What to check, and in what order

| Check | Exercise | Real-world addition |
|---|---|---|
| Unknown fields | `unknown field: <name>` | catches typos that would otherwise silently use a default |
| Missing fields | `missing: <name>` | or fill a **documented** default (the drill) |
| Types | `bool` is not a number, NaN and inf rejected | strings like `"3"` rejected rather than coerced |
| Ranges | `[min, max]` from the schema | ranges from training data, so you never extrapolate far |
| Payload shape | | the body is an object; batch size has a maximum (section 4) |

`isinstance(True, int)` is `True` in Python, which is why the bool check comes first. `math.isfinite` rejects `nan`, `inf` and `-inf`. Note that standard JSON has no NaN, but Python's `json.loads` accepts `NaN` and `Infinity` by default, so they can arrive.

### Report all errors
Return every problem at once (`len(m.validate({}, m.SCHEMA)) == 3`), with HTTP 422 and a machine-readable list. Fixing one error per round trip is miserable for API clients.

### Lax vs strict validation
Many frameworks coerce by default. Pydantic (used by FastAPI) in its default "lax" mode converts the string `"3"` to the int `3`; its strict mode turns coercion off. Coercion is friendly for humans and dangerous for models: `"1,234"` vs `"1.234"` in different locales, or `"3"` meaning "3 years" when the feature is months. For model inputs, prefer strict.

### Range checks aren't drift detection
A value inside `[0, 600]` can still be far from anything seen in training if the training data only went up to 120 months. Validation catches impossible inputs per request. Unusual-but-legal inputs across many requests are lesson 012's job.

### Column order: by name, always
`_to_matrix` builds rows by iterating over the **schema**, so a client's key order can't matter. scikit-learn helps when you train on a pandas DataFrame: the fitted model records `feature_names_in_`, and since scikit-learn 1.2 predicting on a DataFrame whose column names differ from the training ones raises an error. With plain numpy arrays, as in the exercise, there are no names and nothing protects you except your own code.

**Drill:** support optional features. A schema entry may have `"default": <value>`; in `validate`, a missing feature that has a default is not an error; in `_to_matrix`, use `p.get(name, rule["default"])`. The existing `SCHEMA` has no defaults, so all current tests must still pass. Test with `schema = {**m.SCHEMA, "support_tickets": {**m.SCHEMA["support_tickets"], "default": 0}}`: `validate` of `GOOD` without `support_tickets` returns `[]`, and a service saved with that schema predicts the same probability for that payload as for `{**GOOD, "support_tickets": 0}`.

---

## 4. Batch vs online serving

### Where the time goes
For a small scikit-learn model, the arithmetic for one row takes microseconds. Each call also pays for validation, building a numpy array, scikit-learn's input checks and Python function calls. In our run of the exercise, one `predict` took about 0.8 ms (p50), while `predict_batch` on 500 rows took about 4 ms in total, under 0.01 ms per row: roughly 100× cheaper per row. That's what `test_batch_matches_online_and_is_faster` checks.

### Latency is a distribution
Report percentiles, not the mean. The p99 is what one request in a hundred waits, and a page that makes 20 backend calls hits some service's p99 far more often than 1% of the time. Typical causes of a fat tail: garbage collection, cold caches after a deploy, the first request loading a model lazily, noisy neighbours on shared hardware. Load the model and run a warm-up prediction at startup, before the health check reports ready.

### Micro-batching
An online service can collect requests for a few milliseconds and run them as one batch. Throughput rises sharply; each request waits up to the batching window longer. This is how GPU model servers (and LLM servers, which batch decode steps across users) reach high utilisation.

### Choosing a serving shape

| Need | Shape | Notes |
|---|---|---|
| Scores for everyone, refreshed daily | batch job writes to a table | cheapest; predictions can be up to a day stale |
| Answer while the user waits | online service | latency budget; scale on traffic |
| Fresh inputs but expensive model | precompute what you can in batch, finish online | e.g. batch embeddings, online ranking |
| Very high volume, simple model | embed the model in the calling service | no network hop; harder to update independently |

Use the same artifact and the same `_to_matrix` code for all of them, so batch and online scores agree, as the batch test checks.

### Rolling out a new version
- **Shadow**: the new model scores live traffic, results logged and not used.
- **Canary**: a small share of traffic gets the new model; compare metrics before ramping up.
- **A/B test**: a controlled split to measure the business effect.
- **Rollback**: point back to the previous immutable version (section 2).

Returning `model_version` in every response is what makes all four measurable.

**Drill:** add `chunk_size: int = 10_000` to `predict_batch` and run `predict_proba` on slices of at most `chunk_size` rows, so a huge batch job can't exhaust memory (validate everything first, as now). Test that `predict_batch(payloads, chunk_size=7)` returns exactly the same list as the default on 500 payloads. Then add `latency_percentiles(service, payloads)` that times each `service.predict` call with `time.perf_counter()` and returns `np.percentile(ms, [50, 95, 99])`; test that the three values are positive and non-decreasing.

---

## Further reading
- [scikit-learn: Model persistence](https://scikit-learn.org/stable/model_persistence.html)
- [joblib: Persistence](https://joblib.readthedocs.io/en/stable/persistence.html)
- [Python docs: `pickle` (see the security warning)](https://docs.python.org/3/library/pickle.html)
- [ONNX Runtime](https://onnxruntime.ai/docs/)
- [Google: Rules of Machine Learning](https://developers.google.com/machine-learning/guides/rules-of-ml)
- [Pydantic: Strict mode](https://docs.pydantic.dev/latest/concepts/strict_mode/)

Back to [the lesson](README.md).
