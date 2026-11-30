"""Prompt files: each capability keeps its instructions as versioned text files next to its code
(`capabilities/<name>/prompts/<name>_v1.txt`, `modes/<mode>/prompts/...`). This module loads them and holds the two
texts every task shares: the system preamble and the tool-calling protocol.

A registered version never changes: to change a live prompt add `<name>_v2.txt` and register it as v2; the newest
version runs and its version is stored on every usage record.
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path

HERE = Path(__file__).resolve().parent


@cache
def read(path: Path) -> str:
    """A prompt file exactly as written (line endings normalised, one final newline dropped)."""
    raw = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    return raw[:-1] if raw.endswith("\n") else raw


SYSTEM = read(HERE / "system.md")
AGENT_PROTOCOL = read(HERE / "agent_protocol.md")


def with_system(instructions: str) -> str:
    return f"{SYSTEM}\n\n{instructions}"


def agent_template(instructions: str, tool_specs: list[dict]) -> str:
    """An agent's prompt: the preamble, its instructions, and only its own tools (scoped tool access)."""
    tools = "\n".join(json.dumps(t, ensure_ascii=False) for t in tool_specs)
    return f"{SYSTEM}\n\n{instructions}\n\n{AGENT_PROTOCOL.format(tools=tools)}"


def tool_spec(name: str, description: str, properties: dict | None = None, required: list[str] | None = None) -> dict:
    return {"name": name, "description": description,
            "input_schema": {"type": "object", "properties": properties or {}, "required": required or []}}
