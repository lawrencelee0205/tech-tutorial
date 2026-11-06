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
    # TODO: Path(directory).mkdir(parents=True, exist_ok=True); joblib.dump(model, path);
    # json.dumps(metadata, indent=2) with sklearn.__version__ recorded.
    raise NotImplementedError


def load_model(directory: str | Path):
    """Returns (model, metadata). Raise RuntimeError if the artifact was saved with a different sklearn version.

    Pickles are only guaranteed to load correctly in the library version that wrote them. Fail loudly at startup,
    not with subtly wrong predictions later.
    """
    # TODO: read metadata.json first, compare its sklearn_version with sklearn.__version__,
    # then joblib.load the model.
    raise NotImplementedError


def validate(payload: dict, schema: dict) -> list[str]:
    """All problems with one request, as strings (empty list = valid). Check, per feature:

    - missing feature                      -> "missing: <name>"
    - unknown extra field (typo guard)      -> "unknown field: <name>"
    - wrong type: "int" needs an int; "float" accepts int or float; bool is NOT a number;
      NaN/inf are not allowed              -> "<name>: expected <type>"
    - outside [min, max]                    -> "<name>: out of range"
    """
    # TODO: start with unknown fields, then loop over schema.items().
    # Type check: isinstance(value, bool) first (True is an int in Python!), then int / (int, float),
    # then math.isfinite(value). Only range-check values that passed the type check.
    raise NotImplementedError


class ModelService:
    """What a web handler would call. Load once at startup, then serve many requests."""

    def __init__(self, directory: str | Path):
        self.model, self.metadata = load_model(directory)
        self.schema = self.metadata["features"]

    def _to_matrix(self, payloads: list[dict]) -> np.ndarray:
        """Validate every payload, then build an (n, d) float matrix in SCHEMA order (not the payload's order)."""
        # TODO: raise ValidationError(errors) for the first invalid payload (prefix messages with [i] for batches);
        # then np.array([[float(p[name]) for name in self.schema] for p in payloads]).
        raise NotImplementedError

    def predict_batch(self, payloads: list[dict]) -> list[dict]:
        """One vectorised predict_proba call for all rows. Each result:
        {"model_version": str, "churn_probability": float, "churn": bool (probability >= threshold)}
        """
        # TODO: self.model.predict_proba(matrix)[:, 1] once; build one result dict per row.
        # Convert numpy types with float() / bool() so the result is JSON-serialisable.
        raise NotImplementedError

    def predict(self, payload: dict) -> dict:
        """Online prediction for a single request."""
        # TODO: reuse predict_batch.
        raise NotImplementedError
