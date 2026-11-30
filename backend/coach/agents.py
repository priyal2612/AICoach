"""The agent loop: tool calling as structured output over ai.generate.

knxt.ai.public has no provider-native tool calling, so an agent answers each round with an AgentStep: either
tool_calls (run here; their results go into the next round's input as tool_results) or a reply. That works the same
on every provider LiteLLM routes to, and needs no change to the frozen AI contract.

The executor is the code that runs tools for the turn (coach/services/chat.py, Agent). It must return a JSON-safe dict
and never raise: errors go back to the model as {"error": ...} so it can explain them.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from coach.platform import ai
from coach.platform.actor import ActorRef
from coach.schemas import AgentStep

MAX_ROUNDS = 5  # tool rounds per agent run; then it must answer with what it has
MAX_CALLS_PER_ROUND = 4

Executor = Callable[[str, dict[str, Any]], dict[str, Any]]


@dataclass
class AgentRun:
    reply: str
    tool_events: list[dict[str, Any]] = field(default_factory=list)
    latency_ms: int = 0


def _arguments(text: str) -> dict[str, Any] | None:
    try:
        value = json.loads(text or "{}")
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def run(actor: ActorRef, task: str, input: dict[str, Any], executor: Executor,
        max_rounds: int = MAX_ROUNDS) -> AgentRun:
    """Run one agent (a task registered with an AgentStep output) until it replies or runs out of rounds."""
    started = time.monotonic()
    results: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    for round_no in range(max_rounds + 1):
        step = ai.generate(actor, task, {**input, "tool_results": results}, AgentStep)
        if not step.tool_calls or round_no == max_rounds:
            return AgentRun(reply=step.reply.strip(), tool_events=events,
                            latency_ms=int((time.monotonic() - started) * 1000))
        for call in step.tool_calls[:MAX_CALLS_PER_ROUND]:
            args = _arguments(call.arguments)
            if args is None:
                out: dict[str, Any] = {"error": "arguments must be one JSON object"}
            else:
                out = executor(call.name, args)
            events.append({"name": call.name, "input": args or {}, "ok": "error" not in out})
            results.append({"tool": call.name, "arguments": args or {}, "result": out})
    raise AssertionError("unreachable")  # pragma: no cover
