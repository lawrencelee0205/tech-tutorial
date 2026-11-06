"""Lesson 012: run an LLM dependency like any other production dependency: retries with
backoff, model fallback, client-side rate limiting, structured logs and a health summary."""

import math
import random
import sys
import time

# USD per 1M tokens: input, output, cache read. Check the live pricing page.
PRICES = {
    "claude-opus-5-5": (4.00, 20.00, 0.20),
    "claude-sonnet-5-5": (2.00, 10.00, 0.20),
    "claude-haiku-5-5": (0.10, 0.50, 0.01),
}

RETRYABLE_STATUS = {408, 409, 429}  # plus every 5xx (529 = overloaded)


class APIError(Exception):
    """Stand-in for anthropic.APIStatusError: an HTTP status and an optional Retry-After (seconds)."""

    def __init__(self, status_code: int, message: str = "", retry_after: float | None = None):
        super().__init__(f"{status_code} {message}".strip())
        self.status_code = status_code
        self.retry_after = retry_after


def is_retryable(status_code: int) -> bool:
    """408, 409, 429 and any 5xx are worth retrying. Other 4xx are bugs: retrying won't help."""
    return status_code in RETRYABLE_STATUS or status_code >= 500


def backoff_delay(attempt: int, base: float = 1.0, cap: float = 30.0, rand=random.random) -> float:
    """Exponential backoff with full jitter: rand() * min(cap, base * 2**attempt).

    attempt counts from 0. Jitter spreads retries out so a thousand clients that failed
    together don't all retry at the same instant (the thundering herd).
    """
    return rand() * min(cap, base * 2 ** attempt)


def call_with_retries(fn, max_attempts: int = 4, sleep=time.sleep, rand=random.random,
                      base: float = 1.0, cap: float = 30.0):
    """Call fn() until it succeeds, at most max_attempts times in total.

    - Non-retryable APIError: re-raise immediately.
    - Retryable: sleep, then try again. Sleep for e.retry_after when the server sent one,
      otherwise backoff_delay(attempt, base, cap, rand).
    - Out of attempts: re-raise the last error. Don't sleep after the final attempt.
    """
    for attempt in range(max_attempts):
        try:
            return fn()
        except APIError as exc:
            if not is_retryable(exc.status_code) or attempt == max_attempts - 1:
                raise
            delay = exc.retry_after if exc.retry_after is not None else backoff_delay(attempt, base, cap, rand)
            sleep(delay)


def call_with_fallback(call, models: list[str]):
    """Try call(model) for each model in order; return (model, result) from the first success.

    Fall through to the next model only on a retryable APIError (overload, outage, rate limit).
    A non-retryable error (e.g. 400 bad request) would fail on every model: re-raise it at once.
    If every model fails, re-raise the last error.
    """
    last_error = None
    for model in models:
        try:
            return model, call(model)
        except APIError as exc:
            if not is_retryable(exc.status_code):
                raise
            last_error = exc
    raise last_error


class TokenBucket:
    """Client-side rate limiter. Holds up to `capacity` tokens, refilled at `refill_per_s`.

    Use it to stay under your org's requests-per-minute or input-tokens-per-minute limits
    instead of discovering them through 429s. clock is injectable for tests.
    """

    def __init__(self, capacity: float, refill_per_s: float, clock=time.monotonic):
        self.capacity = capacity
        self.refill_per_s = refill_per_s
        self.clock = clock
        self.tokens = capacity
        self.last = clock()

    def try_acquire(self, n: float = 1) -> bool:
        """Refill for the time elapsed since the last call (never above capacity), then take n
        tokens if available. Return True if taken, False (taking nothing) otherwise."""
        now = self.clock()
        self.tokens = min(self.capacity, self.tokens + (now - self.last) * self.refill_per_s)
        self.last = now
        if self.tokens >= n:
            self.tokens -= n
            return True
        return False


def log_record(request_id: str, model: str, usage, latency_s: float, prompt_version: str, status: str = "ok") -> dict:
    """One structured log line per model call. Metadata only: no prompt or response text (PII).

    Keys: request_id, model, prompt_version, status, latency_ms (rounded int), input_tokens,
    output_tokens, cache_read_input_tokens (0 if missing/None), cost_usd.
    usage may be None for failed calls: then all token counts and cost are 0.
    """
    input_tokens = getattr(usage, "input_tokens", 0) or 0
    output_tokens = getattr(usage, "output_tokens", 0) or 0
    cache_read = getattr(usage, "cache_read_input_tokens", 0) or 0
    in_price, out_price, read_price = PRICES[model]
    return {
        "request_id": request_id,
        "model": model,
        "prompt_version": prompt_version,
        "status": status,
        "latency_ms": round(latency_s * 1000),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cache_read_input_tokens": cache_read,
        "cost_usd": (input_tokens * in_price + output_tokens * out_price + cache_read * read_price) / 1_000_000,
    }


def summarize(records: list[dict]) -> dict:
    """Health summary for a dashboard or alert.

    Returns {"requests", "error_rate" (share with status != "ok"), "p95_latency_ms"
    (nearest-rank: sorted values at rank ceil(0.95 * n)), "total_cost_usd",
    "cost_by_prompt_version" ({version: cost})}. Raise ValueError for no records.
    """
    if not records:
        raise ValueError("no records")
    n = len(records)
    latencies = sorted(r["latency_ms"] for r in records)
    by_version = {}
    for r in records:
        by_version[r["prompt_version"]] = by_version.get(r["prompt_version"], 0.0) + r["cost_usd"]
    return {
        "requests": n,
        "error_rate": sum(r["status"] != "ok" for r in records) / n,
        "p95_latency_ms": latencies[max(1, math.ceil(0.95 * n)) - 1],
        "total_cost_usd": sum(r["cost_usd"] for r in records),
        "cost_by_prompt_version": by_version,
    }


if __name__ == "__main__":
    import anthropic
    from dotenv import load_dotenv

    load_dotenv()
    # Turn off the SDK's own retries (default 2) so they don't multiply with ours.
    client = anthropic.Anthropic(max_retries=0, timeout=60.0)
    bucket = TokenBucket(capacity=5, refill_per_s=1)
    records = []

    def call(model):
        def once():
            while not bucket.try_acquire():
                time.sleep(0.2)
            start = time.monotonic()
            try:
                response = client.messages.create(
                    model=model, max_tokens=1024, output_config={"effort": "low"},
                    messages=[{"role": "user", "content": " ".join(sys.argv[1:]) or "Say hi in five words."}],
                )
            except anthropic.APIStatusError as exc:
                retry_after = exc.response.headers.get("retry-after")
                records.append(log_record("-", model, None, time.monotonic() - start, "v1", status=str(exc.status_code)))
                raise APIError(exc.status_code, exc.message, float(retry_after) if retry_after else None) from exc
            except anthropic.APIConnectionError as exc:  # includes timeouts
                records.append(log_record("-", model, None, time.monotonic() - start, "v1", status="connection"))
                raise APIError(503, "connection error") from exc
            records.append(log_record(response._request_id or "-", model, response.usage, time.monotonic() - start, "v1"))
            return response
        return call_with_retries(once)

    model, response = call_with_fallback(call, ["claude-opus-5-5", "claude-sonnet-5-5"])
    print(model, response.stop_reason, "".join(b.text for b in response.content if b.type == "text"))
    print(summarize(records))
