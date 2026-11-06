"""Lesson 011: from a trained pipeline to a versioned artifact behind a validated predict() interface."""

import json
import math
from pathlib import Path

import joblib
import numpy as np
import sklearn
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

# Given: the input contract. Dict order = column order the model was trained with.
SCHEMA = {
    "tenure_months": {"type": "int", "min": 0, "max": 600},
    "monthly_spend": {"type": "float", "min": 0.0, "max": 10_000.0},
    "support_tickets": {"type": "int", "min": 0, "max": 1_000},
}


class ValidationError(ValueError):
    """Raised with a list of human-readable problems; maps naturally to an HTTP 422."""

    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


def train_model(seed: int = 0):
    """Given: a churn model. The preprocessing (scaler) is INSIDE the pipeline, so it ships with the model."""
    rng = np.random.default_rng(seed)
    n = 2000
    X = np.column_stack([rng.integers(0, 120, n), rng.gamma(2.0, 40.0, n), rng.poisson(2, n)]).astype(float)
    logit = -0.04 * X[:, 0] + 0.01 * X[:, 1] + 0.6 * X[:, 2] - 1.5
    y = (rng.random(n) < 1 / (1 + np.exp(-logit))).astype(int)
    model = make_pipeline(StandardScaler(), LogisticRegression()).fit(X, y)
    return model, X, y


# --- Yours ---------------------------------------------------------------------------------------

def save_model(model, directory: str | Path, version: str, schema: dict, metrics: dict, threshold: float = 0.5):
    """Write two files into `directory` (create it if needed):

    model.joblib   the fitted pipeline (preprocessing + model, one object)
    metadata.json  {"version", "sklearn_version", "features" (the schema), "metrics", "threshold"}
    """
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, directory / "model.joblib")
    metadata = {
        "version": version,
        "sklearn_version": sklearn.__version__,
        "features": schema,
        "metrics": metrics,
        "threshold": threshold,
    }
    (directory / "metadata.json").write_text(json.dumps(metadata, indent=2))


def load_model(directory: str | Path):
    """Returns (model, metadata). Raise RuntimeError if the artifact was saved with a different sklearn version.

    Pickles are only guaranteed to load correctly in the library version that wrote them. Fail loudly at startup,
    not with subtly wrong predictions later.
    """
    directory = Path(directory)
    metadata = json.loads((directory / "metadata.json").read_text())
    if metadata["sklearn_version"] != sklearn.__version__:
        raise RuntimeError(
            f"model saved with scikit-learn {metadata['sklearn_version']}, running {sklearn.__version__}"
        )
    return joblib.load(directory / "model.joblib"), metadata


def validate(payload: dict, schema: dict) -> list[str]:
    """All problems with one request, as strings (empty list = valid). Check, per feature:

    - missing feature                      -> "missing: <name>"
    - unknown extra field (typo guard)      -> "unknown field: <name>"
    - wrong type: "int" needs an int; "float" accepts int or float; bool is NOT a number;
      NaN/inf are not allowed              -> "<name>: expected <type>"
    - outside [min, max]                    -> "<name>: out of range"
    """
    errors = [f"unknown field: {key}" for key in payload if key not in schema]
    for name, rule in schema.items():
        if name not in payload:
            errors.append(f"missing: {name}")
            continue
        value = payload[name]
        allowed = (int,) if rule["type"] == "int" else (int, float)
        if isinstance(value, bool) or not isinstance(value, allowed) or not math.isfinite(value):
            errors.append(f"{name}: expected {rule['type']}")
        elif not rule["min"] <= value <= rule["max"]:
            errors.append(f"{name}: out of range")
    return errors


class ModelService:
    """What a web handler would call. Load once at startup, then serve many requests."""

    def __init__(self, directory: str | Path):
        self.model, self.metadata = load_model(directory)
        self.schema = self.metadata["features"]

    def _to_matrix(self, payloads: list[dict]) -> np.ndarray:
        """Validate every payload, then build an (n, d) float matrix in SCHEMA order (not the payload's order)."""
        for i, payload in enumerate(payloads):
            errors = validate(payload, self.schema)
            if errors:
                raise ValidationError([f"[{i}] {e}" for e in errors] if len(payloads) > 1 else errors)
        return np.array([[float(p[name]) for name in self.schema] for p in payloads])

    def predict_batch(self, payloads: list[dict]) -> list[dict]:
        """One vectorised predict_proba call for all rows. Each result:
        {"model_version": str, "churn_probability": float, "churn": bool (probability >= threshold)}
        """
        probabilities = self.model.predict_proba(self._to_matrix(payloads))[:, 1]
        threshold = self.metadata["threshold"]
        return [
            {"model_version": self.metadata["version"], "churn_probability": float(p), "churn": bool(p >= threshold)}
            for p in probabilities
        ]

    def predict(self, payload: dict) -> dict:
        """Online prediction for a single request."""
        return self.predict_batch([payload])[0]
