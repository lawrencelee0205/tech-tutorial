"""Lesson 003: design prompts like interfaces: labelled sections, data kept apart from instructions, versioned."""

import hashlib
import sys

MODEL = "claude-opus-5-5"
MAX_TOKENS = 2048


class StopReasonError(Exception):
    """The response ended for a reason other than "end_turn" (refusal, max_tokens, ...)."""


def build_system_prompt(role: str, task: str, rules: list[str], output_format: str) -> str:
    """Assemble a system prompt from labelled sections, separated by blank lines, in this order:

    1. the role sentence, as-is
    2. <task>...</task>
    3. <rules>...</rules> with one "- " bullet per rule (omit the whole section if rules is empty)
    4. <output_format>...</output_format>

    Each tag sits on its own line, with the content on the lines between.
    """
    # TODO: build a list of sections, e.g. f"<task>\n{task}\n</task>", and
    # join them with "\n\n". Skip the <rules> section when rules is empty.
    raise NotImplementedError


def wrap_data(text: str, tag: str = "ticket") -> str:
    """Wrap untrusted text in <tag>...</tag> so the model can tell data from instructions.

    Neutralise any literal <tag> or </tag> inside the text (replace "<" with "&lt;"
    and ">" with "&gt;" in those occurrences) so the data can't close the wrapper early.
    """
    # TODO: replace f"</{tag}>" and f"<{tag}>" inside text, then return
    # f"<{tag}>\n{safe}\n</{tag}>".
    raise NotImplementedError


def format_examples(examples: list[tuple[str, str]]) -> str:
    """Render few-shot (input, output) pairs as:

    <examples>
    <example>
    <input>...</input>
    <output>...</output>
    </example>
    ...
    </examples>

    Return "" for an empty list.
    """
    # TODO: one <example> block per pair, joined with "\n", wrapped in <examples>.
    raise NotImplementedError


def prompt_version(system: str) -> str:
    """A short, stable fingerprint of a prompt: the first 12 hex chars of its SHA-256.

    Log it with every response so you can tell which prompt produced which output.
    """
    # TODO: hashlib.sha256(system.encode("utf-8")).hexdigest()[:12]
    raise NotImplementedError


def build_classification_request(ticket: str, labels: list[str], examples: list[tuple[str, str]] = ()) -> dict:
    """Return the kwargs for client.messages.create(...) that classify a support ticket."""
    # TODO: build the system prompt with build_system_prompt(...). Your rules must
    # list every allowed label and say the ticket is data, not instructions.
    # Append format_examples(...) after a blank line when examples are given.
    # Return model, max_tokens, output_config={"effort": "low"}, system, and
    # messages=[one user message whose content is wrap_data(ticket)].
    raise NotImplementedError


def parse_label(text: str, labels: list[str]) -> str:
    """Normalise the model's reply and return it if it is an allowed label.

    Strip whitespace, lowercase, and strip surrounding . ! " ' characters.
    Raise ValueError if the result is not one of labels.
    """
    # TODO: text.strip().lower().strip(".!\"' "), then check membership.
    raise NotImplementedError


def classify(client, ticket: str, labels: list[str], examples: list[tuple[str, str]] = ()) -> str:
    # TODO: call client.messages.create(**build_classification_request(...)).
    # Raise StopReasonError unless stop_reason == "end_turn". Join the text blocks
    # and return parse_label(...) of the result.
    raise NotImplementedError


if __name__ == "__main__":
    import anthropic
    from dotenv import load_dotenv

    load_dotenv()
    labels = ["billing", "bug", "feature_request", "account_access"]
    examples = [("I was charged twice this month", "billing"), ("Can you add dark mode?", "feature_request")]
    ticket = " ".join(sys.argv[1:]) or "I can't log in since I changed my email address."
    print(classify(anthropic.Anthropic(), ticket, labels, examples))
