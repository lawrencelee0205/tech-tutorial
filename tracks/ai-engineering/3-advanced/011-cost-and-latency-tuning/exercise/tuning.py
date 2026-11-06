"""Lesson 011: make an LLM feature cheaper and faster without guessing: price real usage,
model prompt caching, find cache busters, route by eval results, and reason about latency."""

import math
import re

MODEL = "claude-opus-5-5"

# USD per 1M tokens. cache_write is the 5-minute TTL write price (1.25x input).
# Check the live pricing page before relying on these.
PRICES = {
    "claude-opus-5-5": {"input": 4.00, "output": 20.00, "cache_write": 5.00, "cache_read": 0.20},
    "claude-sonnet-5-5": {"input": 2.00, "output": 10.00, "cache_write": 2.50, "cache_read": 0.20},
    "claude-haiku-5-5": {"input": 0.10, "output": 0.50, "cache_write": 0.125, "cache_read": 0.01},
}
BATCH_DISCOUNT = 0.5  # the Message Batches API bills all tokens at 50%
MIN_CACHEABLE_TOKENS = 512  # shorter prefixes silently don't cache on these models


def request_cost(model: str, usage, batch: bool = False) -> float:
    """Cost of one response in USD from its usage object.

    usage has input_tokens (uncached input), output_tokens, and optionally
    cache_creation_input_tokens and cache_read_input_tokens (missing or None means 0).
    Batch requests cost BATCH_DISCOUNT times as much.
    """
    # TODO: getattr(usage, "cache_read_input_tokens", 0) or 0 handles missing AND None.
    # Sum each token count times its PRICES[model] rate, divide by 1_000_000, apply the batch discount.
    raise NotImplementedError


def caching_savings(model: str, prefix_tokens: int, suffix_tokens: int, output_tokens: int, n_requests: int) -> dict:
    """Compare n_requests sharing a prefix (all within the cache TTL), without and with caching.

    Uncached: every request pays full input price for prefix + suffix.
    Cached: request 1 writes the prefix (cache_write price); requests 2..n read it (cache_read price).
    The suffix (the varying part) and the output are always full price.
    If prefix_tokens < MIN_CACHEABLE_TOKENS nothing is cached: cached == uncached.
    Returns {"uncached": float, "cached": float, "saving": uncached - cached}.
    """
    # TODO: compute the per-request cost of suffix + output once (always full price).
    # uncached = n * (full-price prefix + rest).
    # cached = one write of the prefix + (n - 1) reads of it + n * rest,
    # unless the prefix is below MIN_CACHEABLE_TOKENS (or n == 0): then cached = uncached.
    raise NotImplementedError


def build_cached_request(instructions: str, reference: str, question: str) -> dict:
    """kwargs for client.messages.create(...) laid out for prompt caching.

    Stable content first, volatile content last: system = [instructions block, reference block],
    with cache_control {"type": "ephemeral"} on the reference block only (the end of the shared
    prefix). The question, which changes every request, goes in messages, after the breakpoint.
    """
    # TODO: system is a list of two text blocks; only the second gets
    # "cache_control": {"type": "ephemeral"}. The question goes in messages.
    raise NotImplementedError


CACHE_BUSTERS = {
    "timestamp": re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}"),
    "uuid": re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.IGNORECASE),
    "request_id": re.compile(r"request[ _-]?id", re.IGNORECASE),
}


def find_cache_busters(prefix: str) -> list[str]:
    """Names of CACHE_BUSTERS patterns found in a prompt prefix, in dict order.

    Any per-request value in the prefix changes its bytes, so every request writes a new
    cache entry and none ever read one: you pay the write premium for nothing.
    """
    # TODO: [name for name, pattern in CACHE_BUSTERS.items() if pattern.search(prefix)]
    raise NotImplementedError


def cheapest_passing_model(pass_rates: dict[str, float], min_pass_rate: float, avg_input: int, avg_output: int) -> str:
    """Route by evidence: the cheapest model (per average request) whose eval pass rate >= min_pass_rate.

    Raise ValueError if no model passes.
    """
    # TODO: keep models with rate >= min_pass_rate, raise ValueError if none,
    # return the one with the lowest avg_input * input price + avg_output * output price.
    raise NotImplementedError


def estimate_latency(output_tokens: int, ttft_s: float, output_tokens_per_s: float) -> dict:
    """Rough latency model: {"ttft": time to first token, "total": ttft + output_tokens / speed}.

    With streaming the user starts reading at ttft; without it they wait for total.
    """
    # TODO: total = ttft + output_tokens / output_tokens_per_s; return both in a dict.
    raise NotImplementedError


def percentile(values: list[float], p: float) -> float:
    """Nearest-rank percentile: sort, take the value at rank ceil(p/100 * n) (1-based, at least 1).

    Raise ValueError for an empty list. Report p50 AND p95/p99: LLM latency has a long tail.
    """
    # TODO: guard the empty list, sort, compute the 1-based rank with math.ceil, index rank - 1.
    raise NotImplementedError


if __name__ == "__main__":
    import anthropic
    from dotenv import load_dotenv

    load_dotenv()
    client = anthropic.Anthropic()
    reference = "\n".join(f"Policy {i}: refunds for plan tier {i} take {i % 7 + 3} business days." for i in range(200))
    print("cache busters:", find_cache_busters(reference) or "none")
    for question in ["How long do tier 12 refunds take?", "And tier 40?"]:
        response = client.messages.create(**build_cached_request("Answer from the policy list.", reference, question))
        u = response.usage
        print(f"written={u.cache_creation_input_tokens} read={u.cache_read_input_tokens} "
              f"uncached={u.input_tokens} cost=${request_cost(MODEL, u):.5f}")
