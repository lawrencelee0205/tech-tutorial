"""Lesson 001: make one LLM API call and handle the response safely."""

import sys

MODEL = "claude-opus-5-5"
MAX_TOKENS = 16000
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class RefusalError(Exception):
    """The model declined the request (stop_reason == "refusal")."""


class TruncatedError(Exception):
    """The answer hit max_tokens and is incomplete."""


def build_request(question: str, system: str | None = None) -> dict:
    """Return the keyword arguments for client.beta.messages.create(...)."""
    request = {
        "model": MODEL,
        "max_tokens": MAX_TOKENS,
        "messages": [{"role": "user", "content": question}],
        "betas": [FALLBACK_BETA],
        "fallbacks": "default",
    }
    if system is not None:
        request["system"] = system
    return request


def extract_text(response) -> str:
    """Return the joined text blocks, or raise on a refusal / truncated answer."""
    if response.stop_reason == "refusal":
        raise RefusalError("model declined the request")
    if response.stop_reason == "max_tokens":
        raise TruncatedError("answer was cut off at max_tokens")
    return "".join(block.text for block in response.content if block.type == "text")


def ask(client, question: str, system: str | None = None) -> str:
    response = client.beta.messages.create(**build_request(question, system))
    return extract_text(response)


if __name__ == "__main__":
    import anthropic
    from dotenv import load_dotenv

    load_dotenv()
    question = " ".join(sys.argv[1:]) or "Explain idempotency in one sentence."
    print(ask(anthropic.Anthropic(), question, system="Answer concisely."))
