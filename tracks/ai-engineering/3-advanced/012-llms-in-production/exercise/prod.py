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
    # TODO: one line using RETRYABLE_STATUS.
    raise NotImplementedError


def backoff_delay(attempt: int, base: float = 1.0, cap: float = 30.0, rand=random.random) -> float:
    """Exponential backoff with full jitter: rand() * min(cap, base * 2**attempt).

    attempt counts from 0. Jitter spreads retries out so a thousand clients that failed
    together don't all retry at the same instant (the thundering herd).
    """
    # TODO: rand() * min(cap, base * 2 ** attempt), and think about why the jitter matters.
    raise NotImplementedError


def call_with_retries(fn, max_attempts: int = 4, sleep=time.sleep, rand=random.random,
                      base: float = 1.0, cap: float = 30.0):
    """Call fn() until it succeeds, at most max_attempts times in total.

    - Non-retryable APIError: re-raise immediately.
    - Retryable: sleep, then try again. Sleep for e.retry_after when the server sent one,
      otherwise backoff_delay(attempt, base, cap, rand).
    - Out of attempts: re-raise the last error. Don't sleep after the final attempt.
    """
    # TODO: for attempt in range(max_attempts): try fn(); except APIError as exc:
    # re-raise if not retryable or this was the last attempt, otherwise sleep
    # (exc.retry_after if not None, else backoff_delay(...)).
    raise NotImplementedError


def call_with_fallback(call, models: list[str]):
    """Try call(model) for each model in order; return (model, result) from the first success.

    Fall through to the next model only on a retryable APIError (overload, outage, rate limit).
    A non-retryable error (e.g. 400 bad request) would fail on every model: re-raise it at once.
    If every model fails, re-raise the last error.
    """
    # TODO: loop over models; remember the last retryable error; re-raise
    # non-retryable errors immediately; raise the last error if nothing succeeded.
    raise NotImplementedError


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
        # TODO: now = self.clock(); add (now - self.last) * self.refill_per_s, capped at
        # self.capacity; update self.last; take n tokens only if there are enough.
        raise NotImplementedError


def log_record(request_id: str, model: str, usage, latency_s: float, prompt_version: str, status: str = "ok") -> dict:
    """One structured log line per model call. Metadata only: no prompt or response text (PII).

    Keys: request_id, model, prompt_version, status, latency_ms (rounded int), input_tokens,
    output_tokens, cache_read_input_tokens (0 if missing/None), cost_usd.
    usage may be None for failed calls: then all token counts and cost are 0.
    """
    # TODO: read token counts with getattr(usage, name, 0) or 0 (works for usage=None too),
    # look up PRICES[model], and build the dict with exactly the keys listed above.
    raise NotImplementedError


def summarize(records: list[dict]) -> dict:
    """Health summary for a dashboard or alert.

    Returns {"requests", "error_rate" (share with status != "ok"), "p95_latency_ms"
    (nearest-rank: sorted values at rank ceil(0.95 * n)), "total_cost_usd",
    "cost_by_prompt_version" ({version: cost})}. Raise ValueError for no records.
    """
    # TODO: guard empty input; count statuses != "ok"; nearest-rank p95 like lesson 011;
    # sum cost overall and per prompt_version.
    raise NotImplementedError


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
