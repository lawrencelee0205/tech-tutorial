from types import SimpleNamespace

import pytest


@pytest.fixture
def m(load):
    return load("prod")


class Flaky:
    """Raises the given errors in order, then returns "ok"."""

    def __init__(self, errors):
        self.errors = list(errors)
        self.calls = 0

    def __call__(self):
        self.calls += 1
        if self.errors:
            raise self.errors.pop(0)
        return "ok"


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


@pytest.mark.parametrize("status,expected", [
    (400, False), (401, False), (404, False), (408, True), (409, True),
    (429, True), (500, True), (503, True), (529, True),
])
def test_is_retryable(m, status, expected):
    assert m.is_retryable(status) is expected


def test_backoff_delay_grows_and_caps(m):
    full = lambda: 1.0
    assert [m.backoff_delay(a, base=1.0, cap=10.0, rand=full) for a in range(5)] == [1.0, 2.0, 4.0, 8.0, 10.0]
    assert m.backoff_delay(3, base=0.5, cap=30.0, rand=lambda: 0.25) == pytest.approx(1.0)


def test_retries_transient_errors_then_succeeds(m):
    fn = Flaky([m.APIError(529), m.APIError(500)])
    sleeps = []
    assert m.call_with_retries(fn, max_attempts=4, sleep=sleeps.append, rand=lambda: 1.0) == "ok"
    assert fn.calls == 3
    assert sleeps == [1.0, 2.0]


def test_honours_retry_after(m):
    fn = Flaky([m.APIError(429, retry_after=7.0)])
    sleeps = []
    m.call_with_retries(fn, sleep=sleeps.append, rand=lambda: 1.0)
    assert sleeps == [7.0]


def test_does_not_retry_client_errors(m):
    fn = Flaky([m.APIError(400, "bad request")])
    sleeps = []
    with pytest.raises(m.APIError) as info:
        m.call_with_retries(fn, sleep=sleeps.append)
    assert info.value.status_code == 400
    assert fn.calls == 1 and sleeps == []


def test_gives_up_after_max_attempts(m):
    fn = Flaky([m.APIError(503)] * 10)
    sleeps = []
    with pytest.raises(m.APIError):
        m.call_with_retries(fn, max_attempts=3, sleep=sleeps.append, rand=lambda: 0.0)
    assert fn.calls == 3
    assert len(sleeps) == 2, "no sleep after the final attempt"


def test_fallback_on_overload(m):
    tried = []

    def call(model):
        tried.append(model)
        if model == "primary":
            raise m.APIError(529, "overloaded")
        return f"answer from {model}"

    assert m.call_with_fallback(call, ["primary", "secondary"]) == ("secondary", "answer from secondary")
    assert tried == ["primary", "secondary"]


def test_fallback_does_not_mask_bad_requests(m):
    tried = []

    def call(model):
        tried.append(model)
        raise m.APIError(400, "invalid request")

    with pytest.raises(m.APIError):
        m.call_with_fallback(call, ["primary", "secondary"])
    assert tried == ["primary"]


def test_fallback_all_fail(m):
    def call(model):
        raise m.APIError(503 if model == "a" else 529)

    with pytest.raises(m.APIError) as info:
        m.call_with_fallback(call, ["a", "b"])
    assert info.value.status_code == 529


def test_token_bucket(m):
    clock = FakeClock()
    bucket = m.TokenBucket(capacity=3, refill_per_s=1.0, clock=clock)
    assert [bucket.try_acquire() for _ in range(4)] == [True, True, True, False]
    clock.now = 1.5
    assert bucket.try_acquire() is True
    assert bucket.try_acquire() is False
    clock.now = 100.0
    assert bucket.try_acquire(3) is True, "refills up to capacity"
    assert bucket.try_acquire(1) is False, "but never above it"


def test_token_bucket_for_token_budgets(m):
    clock = FakeClock()
    itpm = m.TokenBucket(capacity=10_000, refill_per_s=10_000 / 60, clock=clock)
    assert itpm.try_acquire(8_000) is True
    assert itpm.try_acquire(4_000) is False, "a failed acquire takes nothing"
    assert itpm.try_acquire(2_000) is True


def test_log_record(m):
    usage = SimpleNamespace(input_tokens=1000, output_tokens=200, cache_read_input_tokens=5000)
    rec = m.log_record("req_1", "claude-opus-5-5", usage, 1.2345, "a1b2c3")
    assert rec == {
        "request_id": "req_1", "model": "claude-opus-5-5", "prompt_version": "a1b2c3", "status": "ok",
        "latency_ms": 1234, "input_tokens": 1000, "output_tokens": 200, "cache_read_input_tokens": 5000,
        "cost_usd": pytest.approx((1000 * 4 + 200 * 20 + 5000 * 0.20) / 1e6),
    }


def test_log_record_failed_call(m):
    rec = m.log_record("req_2", "claude-sonnet-5-5", None, 0.5, "v1", status="529")
    assert rec["cost_usd"] == 0 and rec["input_tokens"] == 0 and rec["status"] == "529"


def test_summarize(m):
    records = [
        {"status": "ok", "latency_ms": 100 * (i + 1), "cost_usd": 0.01, "prompt_version": "v1"} for i in range(18)
    ] + [
        {"status": "529", "latency_ms": 50, "cost_usd": 0.0, "prompt_version": "v2"},
        {"status": "ok", "latency_ms": 9000, "cost_usd": 0.05, "prompt_version": "v2"},
    ]
    s = m.summarize(records)
    assert s["requests"] == 20
    assert s["error_rate"] == pytest.approx(0.05)
    assert s["p95_latency_ms"] == 1800
    assert s["total_cost_usd"] == pytest.approx(0.23)
    assert s["cost_by_prompt_version"] == {"v1": pytest.approx(0.18), "v2": pytest.approx(0.05)}
    with pytest.raises(ValueError):
        m.summarize([])
