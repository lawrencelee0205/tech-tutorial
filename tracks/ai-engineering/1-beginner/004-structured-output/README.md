# 004 · Structured output

> Track: `ai-engineering` · Level: beginner · Time: ~25 min

## Why it matters (2 min)
Most LLM features don't end in a chat bubble. They end in a database row, an API call or a dashboard, and that needs JSON with a known shape, not prose. The API can guarantee the *shape*. Deciding what the schema should be, and which business rules the model can still get wrong, is design work that stays with you.

## Core concepts (8–10 min)

**Three ways to get JSON, from worst to best:**

| Approach | Problem |
|---|---|
| "Reply in JSON" in the prompt, then `json.loads` | Works most of the time. Fails on a stray "Sure! Here's the JSON:" or a missing brace. |
| Prefill the reply with `{` | Removed: a 400 error on current models. |
| **Structured outputs** with `output_config.format` | The response is constrained to valid JSON matching your schema. |

```python
client.messages.create(
    model="claude-opus-5-5",
    max_tokens=4096,
    messages=[{"role": "user", "content": report}],
    output_config={"format": {"type": "json_schema", "schema": INCIDENT_SCHEMA}},
)
# the text block is now valid JSON for that schema
```

(The older top-level `output_format` parameter is deprecated. Use `output_config`. The Python SDK also has `client.messages.parse(..., output_format=PydanticModel)`, which validates into a Pydantic object for you.)

Schemas for structured outputs should set `"additionalProperties": false` and list every field in `required`. If a field is genuinely optional, say what to use when it's missing (`0`, `""`, `null`) rather than leaving it out.

**What the guarantee doesn't cover:**
1. **Stop reasons.** If the response hits `max_tokens`, the JSON is cut off. On `refusal` there may be no JSON at all. Check `stop_reason` first, as in lesson 001.
2. **Truth.** The schema guarantees `affected_users` is an integer, not that it's the right integer. Business rules ("customer impact must be true when users are affected", "title ≤ 80 chars") are your job.
3. **Your own boundary.** Validate before writing to the database anyway: the schema in the code may drift from the one in the request, a test double may return anything, and defense in depth is cheap. This exercise has you write a small validator so you see what "valid" means. In real code, use `jsonschema` or Pydantic.

**Schema design is API design.** Use enums instead of free strings (`"severity": "high"`, not `"pretty bad"`). Use flat, explicit field names. Keep it small: every field is something the model has to fill in and something you have to evaluate.

## Hands-on (10–15 min)
Implement the TODOs in `exercise/extract.py`, which turns an incident report into a record:

1. `build_request`: send the schema through `output_config.format`.
2. `parse_response`: stop reasons first, then JSON.
3. `validate_schema`: a recursive mini-validator with error paths like `$.services[1]`. Watch out: `isinstance(True, int)` is `True` in Python.
4. `check_business_rules` and `extract_incident`.

```bash
cd tracks/ai-engineering
uv run pytest 1-beginner/004-structured-output
```

**Try it live (optional):** `uv run python 1-beginner/004-structured-output/exercise/extract.py "Search is slow for EU users since 14:00"`

## Check yourself
1. With structured outputs on, why do you still check `stop_reason`?
2. The model extracted `"affected_users": 0` from "about a thousand users saw errors". Which layer should catch that, and how?
3. Why prefer `"severity": {"enum": [...]}` over a free string plus a prompt instruction?

<details>
<summary>Answers</summary>

1. The format guarantee applies to a completed response. On `max_tokens` the JSON is truncated, and on `refusal` there may be nothing to parse.
2. Not the schema: `0` is a valid integer. A business rule can catch some cases (e.g. `customer_impact` true but 0 users). Others are accuracy problems that only an eval with labelled reports will reveal (lesson 008).
3. The enum is enforced by constrained decoding. An instruction is only a request. The enum also documents the contract for downstream code.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (how structured outputs work, what the guarantee misses, boundary validation, business rules, schema design), each with a drill
- [Structured outputs](https://platform.claude.com/docs/en/build-with-claude/structured-outputs)
- [JSON Schema reference](https://json-schema.org/understanding-json-schema/)

## Next
→ [005 · Tool use](../../2-intermediate/005-tool-use/)
