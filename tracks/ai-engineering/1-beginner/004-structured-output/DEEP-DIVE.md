# 004 · Deep dive: Structured output

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/extract.py` plus a test you add to `test_lesson.py`. Check it with `uv run pytest 1-beginner/004-structured-output` (run from `tracks/ai-engineering`). No API key needed: drills use fakes.

Contents:
1. [How structured outputs work](#1-how-structured-outputs-work)
2. [What the guarantee doesn't cover](#2-what-the-guarantee-doesnt-cover)
3. [Validating at your boundary](#3-validating-at-your-boundary)
4. [Business rules](#4-business-rules)
5. [Schema design is API design](#5-schema-design-is-api-design)

---

## 1. How structured outputs work

### Constrained decoding
A model generates one token at a time, choosing from its whole vocabulary. With `output_config.format` set to a JSON schema, the API restricts each choice to tokens that keep the output valid against your schema. A stray "Sure! Here's the JSON:" can't happen, because `S` was never an allowed first token. That's why it's a guarantee about *shape* rather than a strong suggestion.

```python
response = client.messages.create(
    model="claude-opus-5-5",
    max_tokens=4096,
    messages=[{"role": "user", "content": f"<report>\n{report}\n</report>"}],
    output_config={"format": {"type": "json_schema", "schema": INCIDENT_SCHEMA}},
)
```

The JSON arrives as the text of a `text` block. Thinking blocks can still come before it, so keep joining only `type == "text"` blocks, as `parse_response` does.

### The supported schema subset
Structured outputs accept a subset of JSON Schema. The main points:

| Supported | Not supported |
|---|---|
| `object`, `array`, `string`, `integer`, `number`, `boolean`, `null` | Recursive schemas |
| `enum`, `const`, `anyOf`, `allOf`, `$ref` / `$defs` | Numeric bounds (`minimum`, `maximum`, `multipleOf`) |
| String `format`s such as `date-time`, `date`, `email`, `uri`, `uuid` | String length (`minLength`, `maxLength`) |
| `additionalProperties: false` (required on every object) | `additionalProperties` set to anything else |

So "title ≤ 80 characters" or "affected_users ≥ 0" can't live in the schema you send. They become business rules (section 4). Check the [structured outputs docs](https://platform.claude.com/docs/en/build-with-claude/structured-outputs) for the current list before relying on a keyword.

### Latency and caching of schemas
A new schema is compiled the first time it's used, which adds latency to that request. Later requests with the same schema reuse the compiled form for a while. Practical effect: keep schemas stable (a module-level constant like `INCIDENT_SCHEMA`), don't generate a slightly different schema per request.

### The Pydantic path
The Python SDK can build the schema from a Pydantic model and parse the result for you:

```python
from typing import Literal
from pydantic import BaseModel, ConfigDict

class Incident(BaseModel):
    model_config = ConfigDict(extra="forbid")   # emits "additionalProperties": false
    title: str
    severity: Literal["low", "medium", "high", "critical"]
    services: list[str]
    customer_impact: bool
    affected_users: int

response = client.messages.parse(
    model="claude-opus-5-5",
    max_tokens=4096,
    messages=[...],
    output_format=Incident,
)
incident = response.parsed_output   # an Incident instance
```

For constraints the API doesn't support (say a `Field(max_length=80)`), the SDK leaves them out of the schema it sends and checks them on the client after parsing. You still need to check `stop_reason` before trusting `parsed_output`.

**Drill:** write the `Incident` Pydantic model above in `exercise/extract.py` (Pydantic is already installed as an SDK dependency). Add a test that compares `Incident.model_json_schema()` with `INCIDENT_SCHEMA`: same property names, same `required` list (as sets), same `additionalProperties`, and the same `enum` for `severity`. Ignore Pydantic's extra `"title"` keys. This is a drift test: if someone edits one definition and not the other, it fails.

---

## 2. What the guarantee doesn't cover

### Stop reasons, again
The format guarantee applies to a response that finished normally.

| `stop_reason` | What you get | Handling in `parse_response` |
|---|---|---|
| `end_turn` | Complete, schema-valid JSON | Parse it |
| `max_tokens` | JSON cut off mid-value: `{"title": "Chec` | `TruncatedError` |
| `refusal` | Possibly nothing, possibly not matching the schema | `RefusalError` |

On `max_tokens` the fix is a bigger cap or a smaller output (fewer fields, shorter strings, fewer array items). Retrying with the same cap mostly reproduces the same truncation.

### Truth
Constrained decoding controls syntax, not facts. `"affected_users": 0` is a perfectly valid integer, even when the report said "about a thousand users". The model can also:

- pick a plausible enum value when the text doesn't support any (`"severity": "medium"` as a default guess),
- fill a required string with something invented when the source has nothing,
- copy the wrong number when the text has several.

The schema can make these less likely: give the model a legal way to say "unknown" (section 5). The rest is measured with evals on labelled reports (lesson 008).

### Incompatible features
Structured outputs can't be combined with citations (that's a 400) or assistant prefill (which current models reject anyway). Thinking, streaming and the Batches API work with it.

**Drill:** add `extract_with_retry(client, report, max_tokens_steps=(4096, 8192))`. It calls the API with each `max_tokens` value in turn, retries only on `TruncatedError`, and re-raises `RefusalError` and `InvalidOutputError` immediately. Write a `SequenceClient` fake that returns a list of responses in order (the lesson's `FakeClient` returns one canned response), then test: truncated then good returns the incident and sent `max_tokens` 4096 then 8192; refusal is raised after exactly one call.

---

## 3. Validating at your boundary

### Why validate output you were promised is valid
- **Drift.** The schema in the request and the schema your code expects can diverge after a refactor.
- **Other producers.** Test doubles, cached responses, a fallback path with a different model or provider, a replay from a queue. Your function's contract shouldn't depend on which one ran.
- **Defense in depth.** It's cheap, and a bad row in the database is expensive.

### What `validate_schema` teaches
Writing a mini-validator makes JSON Schema concrete:

- **Paths in errors** (`$.services[1]`) are what make validation errors actionable in logs.
- **Collect all errors**, don't stop at the first. One log line with every problem beats five deploys.
- **Python's type quirks.** `bool` is a subclass of `int`, so `isinstance(True, int)` is `True`. JSON distinguishes them; your validator must too. The same trap exists for `number`: an `int` is a valid JSON number, a `bool` is not.

### In real code
Use a maintained library, not your own validator:

| Tool | Good for |
|---|---|
| `jsonschema` (Python package) | Validating dicts against the exact JSON schema you sent; full draft support |
| Pydantic | Parsing into typed objects with defaults and custom validators; generating the schema from code |

Pydantic gives you typed objects downstream, which catches a different class of bug (a typo in `incident["affected_user"]` is a `KeyError` at runtime, but `incident.affected_user` is caught by a type checker).

### Fail loudly, and keep the evidence
When validation fails, log the raw text, the errors, the prompt version and the request ID, then raise. Don't "repair" the output silently (dropping unknown fields, coercing `"12"` to `12`) unless you've decided that repair is part of the contract and you count how often it happens.

**Drill:** extend `validate_schema` to support `"type": "number"` (accept `int` and `float`, reject `bool`) and `"type": "null"` (accept only `None`). Add tests against small inline schemas: `validate_schema(1.5, {"type": "number"}) == []`, `validate_schema(True, {"type": "number"}) != []`, `validate_schema(None, {"type": "null"}) == []` and `validate_schema(0, {"type": "null"}) != []`.

---

## 4. Business rules

### What the schema can't say
Some rules can't be expressed in the schema subset you can send (length, ranges). Others span several fields ("`customer_impact` must be true when `affected_users > 0`"), or need outside data ("every service must exist in the service catalog"). Those live in `check_business_rules`.

| Rule | Where it belongs |
|---|---|
| Field is present, right type | Schema (enforced by decoding) |
| Value is one of a fixed set | Schema `enum` |
| Length, range | Business rule (not supported in the sent schema) |
| Cross-field consistency | Business rule |
| References real entities | Business rule, with a lookup |
| Is it *correct*? | Evals |

### Make errors machine-readable
`check_business_rules` returns human sentences. That's fine for logs but awkward for metrics and for feeding the error back to the model. A small structure helps:

```python
{"field": "customer_impact", "code": "inconsistent", "message": "must be true when users are affected"}
```

Then you can count failures by `code` in dashboards, and you can tell a retry prompt exactly which field to fix.

### Retry with feedback, carefully
A common pattern on a rule violation: send the errors back to the model and ask for a corrected record. It often works, but:

- cap it (one retry, not a loop),
- log both attempts,
- never let the retry relax the rules,
- remember it doubles cost on failures.

If one rule fails often, fix the prompt or the schema instead. For example, an explicit instruction about `customer_impact` usually removes most violations.

**Drill:** add a rule to `check_business_rules`: `services` must not contain duplicates, compared case-insensitively after stripping whitespace (`["checkout", "Checkout "]` is a violation). Add a test for the duplicate case and confirm `check_business_rules(GOOD) == []` still holds. Then add one more test showing that `extract_incident` reports this error through `InvalidOutputError.errors`.

---

## 5. Schema design is API design

### Principles

| Principle | Example |
|---|---|
| Enums over free strings | `"severity": {"enum": ["low", "medium", "high", "critical"]}` |
| Give "unknown" a legal value | `"affected_users": {"anyOf": [{"type": "integer"}, {"type": "null"}]}`, with `null` meaning "the report doesn't say" |
| Flat and explicit | `affected_users`, not `impact.users.count` |
| Describe fields | A `"description"` on each property tells the model what to put there |
| Keep it small | Every field is something to fill in, validate and evaluate |
| Order fields sensibly | The model writes fields in order; putting a short `reasoning` or `evidence` field before a judgment field can help when you want a justification stored |

### The "unknown" problem
The lesson's system prompt says "Use 0 for affected_users when the report gives no number". That makes `0` mean two things: "nobody affected" and "not stated". Downstream code can't tell them apart, and a business rule like "`customer_impact` implies users > 0" becomes impossible to enforce correctly. A nullable field fixes the ambiguity at the cost of handling `None` everywhere. Pick one meaning per value.

### Versioning
A schema is a contract with your downstream code. Adding an optional field is usually safe; renaming, removing or changing a type isn't. Store a `schema_version` with each extracted record so you know which contract produced it when you migrate.

**Drill:** add `anyOf` support to `validate_schema`: a value is valid if it validates against at least one subschema; otherwise report one error at the current path (for example `"$.affected_users: does not match any allowed type"`). Test it with the inline schema `{"anyOf": [{"type": "integer"}, {"type": "null"}]}` on `5`, `None` and `"5"`. Leave `INCIDENT_SCHEMA` unchanged so the existing tests still pass, and note in a comment which meaning of `0` you would pick if you did change it.

---

## Further reading
- [Structured outputs](https://platform.claude.com/docs/en/build-with-claude/structured-outputs)
- [Understanding JSON Schema](https://json-schema.org/understanding-json-schema/)
- [Pydantic documentation](https://docs.pydantic.dev/)
- [jsonschema (Python)](https://python-jsonschema.readthedocs.io/)

Back to [the lesson](README.md).
