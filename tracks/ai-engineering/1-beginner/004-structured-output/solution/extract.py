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
    return {
        "model": MODEL,
        "max_tokens": MAX_TOKENS,
        "system": (
            "You turn free-text incident reports into structured records for an on-call dashboard. "
            "Use 0 for affected_users when the report gives no number."
        ),
        "messages": [{"role": "user", "content": f"<report>\n{report}\n</report>"}],
        "output_config": {
            "effort": "low",
            "format": {"type": "json_schema", "schema": INCIDENT_SCHEMA},
        },
    }


def parse_response(response) -> dict:
    """Check stop_reason, then parse the joined text blocks as JSON.

    refusal -> RefusalError, max_tokens -> TruncatedError (the JSON is cut off),
    text that isn't valid JSON -> InvalidOutputError.
    """
    if response.stop_reason == "refusal":
        raise RefusalError("model declined the request")
    if response.stop_reason == "max_tokens":
        raise TruncatedError("output hit max_tokens, JSON is incomplete")
    text = "".join(block.text for block in response.content if block.type == "text")
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise InvalidOutputError(f"not valid JSON: {exc}") from exc


def validate_schema(value, schema: dict, path: str = "$") -> list[str]:
    """Validate value against a small subset of JSON Schema. Return a list of errors, [] if valid.

    Supported: type object (properties, required, additionalProperties: false),
    array (items), string, integer, boolean, and enum. Each error starts with its path,
    e.g. "$.severity: ..." or "$.services[1]: ...".
    Careful: in Python, True is an int. A boolean is NOT a valid integer.
    """
    errors = []
    kind = schema.get("type")
    if kind == "object":
        if not isinstance(value, dict):
            return [f"{path}: expected object"]
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{path}.{key}: missing required field")
        properties = schema.get("properties", {})
        for key, item in value.items():
            if key in properties:
                errors.extend(validate_schema(item, properties[key], f"{path}.{key}"))
            elif schema.get("additionalProperties") is False:
                errors.append(f"{path}.{key}: unexpected field")
    elif kind == "array":
        if not isinstance(value, list):
            return [f"{path}: expected array"]
        for i, item in enumerate(value):
            errors.extend(validate_schema(item, schema.get("items", {}), f"{path}[{i}]"))
    elif kind == "string" and not isinstance(value, str):
        errors.append(f"{path}: expected string")
    elif kind == "integer" and (not isinstance(value, int) or isinstance(value, bool)):
        errors.append(f"{path}: expected integer")
    elif kind == "boolean" and not isinstance(value, bool):
        errors.append(f"{path}: expected boolean")
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: {value!r} not in {schema['enum']}")
    return errors


def check_business_rules(incident: dict) -> list[str]:
    """Rules a schema can't express. Return a list of errors, [] if fine.

    - title: 1-80 characters after stripping
    - services: at least one
    - affected_users: >= 0
    - customer_impact must be True when affected_users > 0
    """
    errors = []
    if not 1 <= len(incident["title"].strip()) <= 80:
        errors.append("title must be 1-80 characters")
    if not incident["services"]:
        errors.append("at least one service is required")
    if incident["affected_users"] < 0:
        errors.append("affected_users must be >= 0")
    if incident["affected_users"] > 0 and not incident["customer_impact"]:
        errors.append("customer_impact must be true when users are affected")
    return errors


def extract_incident(client, report: str) -> dict:
    """Call the model, parse, validate schema then business rules. Raise InvalidOutputError with all errors."""
    data = parse_response(client.messages.create(**build_request(report)))
    errors = validate_schema(data, INCIDENT_SCHEMA)
    if errors:
        raise InvalidOutputError(errors)
    errors = check_business_rules(data)
    if errors:
        raise InvalidOutputError(errors)
    return data


if __name__ == "__main__":
    import anthropic
    from dotenv import load_dotenv

    load_dotenv()
    report = " ".join(sys.argv[1:]) or (
        "Since 09:40 checkout and payments-api return 502s. About 1,200 users saw failed payments. "
        "Rolled back deploy 4812, error rate dropping."
    )
    print(json.dumps(extract_incident(anthropic.Anthropic(), report), indent=2))
