import numpy as np
import pytest
from sklearn.linear_model import LogisticRegression

nan = np.nan


@pytest.fixture
def m(load):
    return load("features")


def test_imputer_uses_training_medians(m):
    X_train = np.array([[1.0, 10.0], [nan, 20.0], [3.0, nan], [5.0, 40.0]])
    medians = m.fit_median_imputer(X_train)
    np.testing.assert_allclose(medians, [3.0, 20.0])
    X_test = np.array([[nan, nan], [7.0, 8.0]])
    out = m.impute(X_test, medians)
    np.testing.assert_allclose(out, [[3.0, 20.0, 1.0, 1.0], [7.0, 8.0, 0.0, 0.0]])


def test_one_hot_handles_unseen_categories(m):
    cats = m.fit_categories(["pro", "basic", "pro", "enterprise"])
    assert cats == ["basic", "enterprise", "pro"]
    out = m.one_hot_encode(["pro", "trial", "basic"], cats)  # "trial" appeared after training
    np.testing.assert_array_equal(out, [[0, 0, 1], [0, 0, 0], [1, 0, 0]])


def test_text_features(m):
    assert m.tokenize("Refund NOT received!!") == ["refund", "not", "received"]
    docs = ["the app is slow", "Slow, slow login", "love the app"]
    vocab = m.build_vocabulary(docs, min_count=2)
    assert vocab == {"app": 0, "slow": 1, "the": 2}
    bow = m.bag_of_words(["slow slow app", "brand new words"], vocab)
    np.testing.assert_array_equal(bow, [[1, 2, 0], [0, 0, 0]])


def test_suspicious_features_catches_leaks(m):
    rng = np.random.default_rng(0)
    y = rng.integers(0, 2, 500)
    honest = rng.normal(size=500) + 0.8 * y  # useful, but noisy like real signal
    noise = rng.normal(size=500)
    leak = y + rng.normal(scale=0.05, size=500)  # e.g. "refund_issued" when predicting "churned"
    flipped_leak = -leak
    X = np.column_stack([honest, noise, leak, flipped_leak])
    assert m.suspicious_features(X, y) == [2, 3]


def make_customers(n, rng, plans):
    """Synthetic churn data: numbers with gaps, a plan category, and a support-ticket message."""
    churn = rng.integers(0, 2, n)
    tenure = rng.normal(30, 10, n) - 12 * churn
    spend = rng.normal(50, 15, n)
    spend[rng.random(n) < 0.2 + 0.3 * churn] = nan  # churners skip the optional field more often
    plan = [plans[i] for i in rng.integers(0, len(plans), n)]
    happy = ["thanks", "great", "works", "love", "fast"]
    angry = ["cancel", "refund", "slow", "broken", "angry"]
    text = [
        " ".join(rng.choice(angry if c and rng.random() < 0.7 else happy, size=4)) for c in churn
    ]
    return np.column_stack([tenure, spend]), plan, text, churn


def test_preprocessor_end_to_end(m):
    rng = np.random.default_rng(1)
    num_tr, plan_tr, text_tr, y_tr = make_customers(600, rng, ["basic", "pro", "enterprise"])
    num_te, plan_te, text_te, y_te = make_customers(300, rng, ["basic", "pro", "enterprise", "trial"])
    prep = m.Preprocessor().fit(num_tr, plan_tr, text_tr)
    Z_tr, Z_te = prep.transform(num_tr, plan_tr, text_tr), prep.transform(num_te, plan_te, text_te)
    assert Z_tr.shape[1] == Z_te.shape[1]  # same columns, even with an unseen plan in test
    assert not np.isnan(Z_te).any()
    acc = LogisticRegression().fit(Z_tr, y_tr).score(Z_te, y_te)
    assert acc > 0.8
