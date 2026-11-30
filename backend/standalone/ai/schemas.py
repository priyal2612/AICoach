"""Structured output: the strict JSON schema sent to the provider for a Pydantic output model.

Strict mode wants every object closed (`additionalProperties: false`) with every property required, and accepts
only a core set of keywords. Constraints it may not accept (lengths, ranges, patterns) move into the description as
hints; Pydantic still validates the answer against the full model.
"""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel

KEEP = {"type", "properties", "required", "additionalProperties", "items", "enum", "const", "anyOf", "$ref",
         "$defs", "description"}
_HINTS = {
    "minLength": "at least {} characters", "maxLength": "at most {} characters",
    "minItems": "at least {} items", "maxItems": "at most {} items",
    "minimum": "at least {}", "maximum": "at most {}", "exclusiveMinimum": "above {}", "exclusiveMaximum": "below {}",
    "pattern": "matching {}", "format": "format {}",
}


def schema_name(model: type[BaseModel]) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "_", model.__name__)[:64] or "Output"


def strict_schema(model: type[BaseModel]) -> dict[str, Any]:
    return _strict(model.model_json_schema())


def _strict(node: Any) -> Any:
    if isinstance(node, list):
        return [_strict(item) for item in node]
    if not isinstance(node, dict):
        return node
    if "$ref" in node:
        return {"$ref": node["$ref"]}
    if len(node.get("allOf", [])) == 1:
        merged = {**node["allOf"][0], **{k: v for k, v in node.items() if k != "allOf"}}
        return _strict(merged)
    out: dict[str, Any] = {}
    hints = [text.format(node[key]) for key, text in _HINTS.items() if key in node]
    for key, value in node.items():
        if key in ("properties", "$defs"):
            out[key] = {name: _strict(sub) for name, sub in value.items()}
        elif key == "oneOf":
            out["anyOf"] = _strict(value)
        elif key in ("items", "anyOf"):
            out[key] = _strict(value)
        elif key in KEEP:
            out[key] = value
    if hints:
        out["description"] = "; ".join(filter(None, [out.get("description", ""), ", ".join(hints)]))
    if out.get("type") == "object" or "properties" in out:
        out["properties"] = out.get("properties", {})
        out["required"] = list(out["properties"])
        out["additionalProperties"] = False
    return out
