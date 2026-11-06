"""Lesson 002: estimate what an LLM feature costs and keep conversations inside a token budget."""

# USD per 1M tokens: (input, output). Check the live pricing page before relying on these.
PRICES = {
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),  # prompts up to 100K tokens
}


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    """Cost of one request in USD. Raise KeyError for an unknown model."""
    # TODO: look up the (input, output) price per 1M tokens in PRICES.
    raise NotImplementedError


def monthly_cost(model: str, requests_per_day: int, avg_input: int, avg_output: int, days: int = 30) -> float:
    """Cost of running a feature for a month at a steady request rate."""
    # TODO: reuse cost_usd.
    raise NotImplementedError


def conversation_input_tokens(turn_tokens: list[int]) -> int:
    """Total input tokens billed over a whole chat.

    turn_tokens[i] is the size of message i. Because the API is stateless, the
    request that produces message i resends messages 0..i-1, so a chat's input
    cost grows roughly with the square of its length. Only assistant replies
    (odd i) trigger a request; their input is every message before them.
    """
    # TODO: for each assistant message (odd index i), add up everything before it.
    raise NotImplementedError


def trim_history(messages: list[dict], max_tokens: int, count) -> list[dict]:
    """Drop the oldest messages until count(messages) <= max_tokens.

    The result must start with a "user" message (the API requires it), so keep
    dropping until that holds too. Never drop the last message. Raise
    ValueError if even the last message alone does not fit.
    """
    # TODO: copy the list, then pop from the front while it is too big or does
    # not start with a user message. Don't mutate the caller's list.
    raise NotImplementedError


if __name__ == "__main__":
    import anthropic
    from dotenv import load_dotenv

    load_dotenv()
    client = anthropic.Anthropic()
    messages = [{"role": "user", "content": "Summarize the CAP theorem for a backend engineer."}]
    tokens = client.messages.count_tokens(model="claude-opus-5-5", messages=messages).input_tokens
    print(f"{tokens} input tokens -> ${cost_usd('claude-opus-5-5', tokens, 500):.5f} with a 500-token answer")
