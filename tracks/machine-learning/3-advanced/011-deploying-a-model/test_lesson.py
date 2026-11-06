import json
import time

import numpy as np
import pytest


@pytest.fixture
def m(load):
    return load("deploy")


@pytest.fixture
def save_artifact(m, tmp_path):
    """Call inside a test: trains, saves with YOUR save_model, returns (directory, model, X)."""

    def _save():
        model, X, y = m.train_model(seed=0)
        m.save_model(model, tmp_path / "churn", version="2026-11-01.1", schema=m.SCHEMA,
                     metrics={"train_accuracy": model.score(X, y)}, threshold=0.4)
        return tmp_path / "churn", model, X

    return _save


GOOD = {"tenure_months": 3, "monthly_spend": 250.0, "support_tickets": 6}


def test_save_and_load_roundtrip(m, save_artifact):
    directory, model, X = save_artifact()
    assert sorted(p.name for p in directory.iterdir()) == ["metadata.json", "model.joblib"]
    loaded, meta = m.load_model(directory)
    assert meta["version"] == "2026-11-01.1"
    assert meta["features"] == m.SCHEMA and meta["threshold"] == 0.4
    np.testing.assert_allclose(loaded.predict_proba(X[:20]), model.predict_proba(X[:20]))


def test_load_refuses_a_different_library_version(m, save_artifact):
    directory, _, _ = save_artifact()
    meta = json.loads((directory / "metadata.json").read_text())
    meta["sklearn_version"] = "0.0.1"
    (directory / "metadata.json").write_text(json.dumps(meta))
    with pytest.raises(RuntimeError):
        m.load_model(directory)


@pytest.mark.parametrize(
    "change, expected",
    [
        ({"tenure_months": None}, "missing: tenure_months"),
        ({"suport_tickets": 1}, "unknown field: suport_tickets"),
        ({"tenure_months": "3"}, "tenure_months: expected int"),
        ({"tenure_months": 3.5}, "tenure_months: expected int"),
        ({"support_tickets": True}, "support_tickets: expected int"),
        ({"monthly_spend": float("nan")}, "monthly_spend: expected float"),
        ({"monthly_spend": -10.0}, "monthly_spend: out of range"),
        ({"tenure_months": 9999}, "tenure_months: out of range"),
    ],
)
def test_validate_rejects_bad_input(m, change, expected):
    payload = {**GOOD, **change}
    payload = {k: v for k, v in payload.items() if v is not None}
    assert expected in m.validate(payload, m.SCHEMA)


def test_validate_accepts_good_input(m):
    assert m.validate(GOOD, m.SCHEMA) == []
    assert m.validate({**GOOD, "monthly_spend": 250}, m.SCHEMA) == []  # an int is a fine float
    assert len(m.validate({}, m.SCHEMA)) == 3  # report ALL problems, not just the first


def test_service_predicts(m, save_artifact):
    directory, model, _ = save_artifact()
    service = m.ModelService(directory)
    result = service.predict(GOOD)
    assert set(result) == {"model_version", "churn_probability", "churn"}
    assert result["model_version"] == "2026-11-01.1"
    assert type(result["churn_probability"]) is float and type(result["churn"]) is bool
    expected = model.predict_proba(np.array([[3, 250.0, 6]]))[0, 1]
    assert result["churn_probability"] == pytest.approx(expected)
    assert result["churn"] == (expected >= 0.4)
    json.dumps(result)  # must be serialisable as an HTTP response

    reordered = dict(reversed(list(GOOD.items())))  # clients don't promise key order
    assert service.predict(reordered) == result

    with pytest.raises(m.ValidationError) as err:
        service.predict({"tenure_months": 3})
    assert "missing: monthly_spend" in err.value.errors


def test_batch_matches_online_and_is_faster(m, save_artifact):
    directory, _, X = save_artifact()
    service = m.ModelService(directory)
    payloads = [dict(zip(m.SCHEMA, (int(a), float(b), int(c)))) for a, b, c in X[:500]]

    start = time.perf_counter()
    online = [service.predict(p) for p in payloads]
    online_time = time.perf_counter() - start

    start = time.perf_counter()
    batch = service.predict_batch(payloads)
    batch_time = time.perf_counter() - start

    for a, b in zip(online, batch):
        assert a["churn_probability"] == pytest.approx(b["churn_probability"])
    assert batch_time < online_time / 5  # per-call overhead dominates tiny models
