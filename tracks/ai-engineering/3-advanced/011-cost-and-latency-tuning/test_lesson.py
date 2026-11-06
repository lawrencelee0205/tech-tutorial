from types import SimpleNamespace

import pytest

OPUS, SONNET, HAIKU = "claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"


@pytest.fixture
def m(load):
    return load("tuning")


def usage(inp, out, written=None, read=None):
    return SimpleNamespace(input_tokens=inp, output_tokens=out,
                           cache_creation_input_tokens=written, cache_read_input_tokens=read)


def test_request_cost_plain(m):
    assert m.request_cost(OPUS, usage(1_000_000, 1_000_000)) == pytest.approx(24.0)
    assert m.request_cost(OPUS, SimpleNamespace(input_tokens=1000, output_tokens=0)) == pytest.approx(0.004)


def test_request_cost_with_cache_fields(m):
    # 10k written at $5/M + 90k read at $0.20/M + 1k uncached at $4/M + 500 out at $20/M
    cost = m.request_cost(OPUS, usage(1_000, 500, written=10_000, read=90_000))
    assert cost == pytest.approx(0.05 + 0.018 + 0.004 + 0.01)


def test_request_cost_batch_discount(m):
    assert m.request_cost(SONNET, usage(1_000_000, 0), batch=True) == pytest.approx(1.0)


def test_caching_savings(m):
    # 20k-token shared prefix, 200-token question, 300-token answer, 100 requests on Opus 5.5
    s = m.caching_savings(OPUS, 20_000, 200, 300, 100)
    rest = (200 * 4 + 300 * 20) / 1e6
    assert s["uncached"] == pytest.approx(100 * (20_000 * 4 / 1e6 + rest))
    assert s["cached"] == pytest.approx(20_000 * 5 / 1e6 + 99 * 20_000 * 0.20 / 1e6 + 100 * rest)
    assert s["saving"] == pytest.approx(s["uncached"] - s["cached"])
    assert s["saving"] > 0.8 * s["uncached"], "a big shared prefix should save >80%"


def test_caching_single_request_costs_more(m):
    s = m.caching_savings(OPUS, 20_000, 200, 300, 1)
    assert s["saving"] < 0, "one request pays the write premium with no reads"


def test_caching_below_minimum_prefix(m):
    s = m.caching_savings(OPUS, 300, 50, 50, 100)
    assert s["cached"] == s["uncached"] and s["saving"] == 0


def test_build_cached_request_layout(m):
    req = m.build_cached_request("Be concise.", "BIG REFERENCE DOC", "What is X?")
    system = req["system"]
    assert [b["text"] for b in system] == ["Be concise.", "BIG REFERENCE DOC"]
    assert "cache_control" not in system[0]
    assert system[1]["cache_control"] == {"type": "ephemeral"}
    assert req["messages"] == [{"role": "user", "content": "What is X?"}]
    assert "What is X?" not in str(system), "volatile content must come after the breakpoint"


def test_find_cache_busters(m):
    prefix = ("You are helpful. Current time: 2026-11-06T09:41:00Z. "
              "Request ID: 3f2b6c1e-8a4d-4b7e-9c0a-1d2e3f4a5b6c")
    assert m.find_cache_busters(prefix) == ["timestamp", "uuid", "request_id"]
    assert m.find_cache_busters("You are a helpful assistant for Acme.") == []


def test_cheapest_passing_model(m):
    rates = {OPUS: 0.97, SONNET: 0.95, HAIKU: 0.91}
    assert m.cheapest_passing_model(rates, 0.90, 2000, 300) == HAIKU
    assert m.cheapest_passing_model(rates, 0.93, 2000, 300) == SONNET
    assert m.cheapest_passing_model(rates, 0.96, 2000, 300) == OPUS
    with pytest.raises(ValueError):
        m.cheapest_passing_model(rates, 0.99, 2000, 300)


def test_estimate_latency(m):
    est = m.estimate_latency(output_tokens=600, ttft_s=0.8, output_tokens_per_s=60)
    assert est == {"ttft": 0.8, "total": pytest.approx(10.8)}


def test_percentile(m):
    latencies = [1.2, 0.9, 1.0, 1.1, 9.5, 1.3, 1.0, 1.4, 1.1, 1.2]
    assert m.percentile(latencies, 50) == 1.1
    assert m.percentile(latencies, 95) == 9.5
    assert m.percentile(latencies, 0) == 0.9
    with pytest.raises(ValueError):
        m.percentile([], 50)
