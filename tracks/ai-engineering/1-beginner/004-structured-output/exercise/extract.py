"""Lesson 004: get machine-readable JSON out of a model, and still validate it at the boundary."""

import json
import sys

MODEL = "claude-opus-5-5"
MAX_TOKENS = 4096

SEVERITIES = ["low", "medium", "high", "critical"]

INCIDENT_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "severity": {"type": "string", "enum": SEVERITIES},
        "services": {"type": "array", "items": {"type": "string"}},
        "customer_impact": {"type": "boolean"},
        "affected_users": {"type": "integer"},
    },
    "required": ["title", "severity", "services", "customer_impact", "affected_users"],
    "additionalProperties": False,
}


class RefusalError(Exception):
    pass


class TruncatedError(Exception):
    pass


class InvalidOutputError(Exception):
    def __init__(self, errors):
        super().__init__("; ".join(errors) if isinstance(errors, list) else errors)
        self.errors = errors if isinstance(errors, list) else [errors]


def build_request(report: str) -> dict:
    """kwargs for client.messages.create(...) that return JSON matching INCIDENT_SCHEMA."""
    # TODO: return model, max_tokens, a short system prompt, one user message
    # containing the report wrapped in <report> tags, and
    # output_config={"effort": "low", "format": {"type": "json_schema", "schema": INCIDENT_SCHEMA}}.
    raise NotImplementedError


def parse_response(response) -> dict:
    """Check stop_reason, then parse the joined text blocks as JSON.

    refusal -> RefusalError, max_tokens -> TruncatedError (the JSON is cut off),
    text that isn't valid JSON -> InvalidOutputError.
    """
    # TODO: check stop_reason first. Join the .text of "text" blocks and
    # json.loads it; turn json.JSONDecodeError into InvalidOutputError.
    raise NotImplementedError


def validate_schema(value, schema: dict, path: str = "$") -> list[str]:
    """Validate value against a small subset of JSON Schema. Return a list of errors, [] if valid.

    Supported: type object (properties, required, additionalProperties: false),
    array (items), string, integer, boolean, and enum. Each error starts with its path,
    e.g. "$.severity: ..." or "$.services[1]: ...".
    Careful: in Python, True is an int. A boolean is NOT a valid integer.
    """
    # TODO: branch on schema.get("type"):
    #   object  -> check isinstance dict, missing required keys, recurse into
    #              known properties with path f"{path}.{key}", flag unknown keys
    #              when additionalProperties is False
    #   array   -> check list, recurse into each item with path f"{path}[{i}]"
    #   string / integer / boolean -> isinstance checks (exclude bool for integer)
    # Then, if "enum" is in schema, check membership.
    raise NotImplementedError


def check_business_rules(incident: dict) -> list[str]:
    """Rules a schema can't express. Return a list of errors, [] if fine.

    - title: 1-80 characters after stripping
    - services: at least one
    - affected_users: >= 0
    - customer_impact must be True when affected_users > 0
    """
    # TODO: one `if` per rule, appending a human-readable message.
    raise NotImplementedError


def extract_incident(client, report: str) -> dict:
    """Call the model, parse, validate schema then business rules. Raise InvalidOutputError with all errors."""
    # TODO: client.messages.create(**build_request(report)) -> parse_response ->
    # validate_schema (raise if errors) -> check_business_rules (raise if errors).
    raise NotImplementedError


if __name__ == "__main__":
    import anthropic
    from dotenv import load_dotenv

    load_dotenv()
    report = " ".join(sys.argv[1:]) or (
        "Since 09:40 checkout and payments-api return 502s. About 1,200 users saw failed payments. "
        "Rolled back deploy 4812, error rate dropping."
    )
    print(json.dumps(extract_incident(anthropic.Anthropic(), report), indent=2))
