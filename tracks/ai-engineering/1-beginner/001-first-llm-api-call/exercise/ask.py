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
    # TODO: return a dict with model, max_tokens, messages (one user message),
    # betas=[FALLBACK_BETA] and fallbacks="default".
    # Only include "system" when it is not None.
    raise NotImplementedError


def extract_text(response) -> str:
    """Return the joined text blocks, or raise on a refusal / truncated answer."""
    # TODO: check response.stop_reason first ("refusal" -> RefusalError,
    # "max_tokens" -> TruncatedError), then join the .text of every block
    # whose .type is "text". Skip other block types such as "thinking".
    raise NotImplementedError


def ask(client, question: str, system: str | None = None) -> str:
    # TODO: call client.beta.messages.create with build_request(...) and
    # return extract_text(...) of the response.
    raise NotImplementedError


if __name__ == "__main__":
    import anthropic
    from dotenv import load_dotenv

    load_dotenv()
    question = " ".join(sys.argv[1:]) or "Explain idempotency in one sentence."
    print(ask(anthropic.Anthropic(), question, system="Answer concisely."))
