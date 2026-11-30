"""Guidance: the one Coach capability that is an agent - the model decides which read tools it needs (shared
graph_runtime/tool_agent.py: agent ⇄ tools, at most MAX_ROUNDS)."""

from __future__ import annotations

from typing import Any

from ai_coach import prompts
from ai_coach.capabilities.guidance import tools
from ai_coach.domain.entities import CapabilityResult
from platform_core.graph_runtime import tool_agent
from platform_core.security.actor import ActorRef

MAX_ROUNDS = 3


def run(actor: ActorRef, args: dict[str, Any], context: dict[str, Any]) -> CapabilityResult:
    payload = {"instruction": args.get("instruction", ""), "candidate_message": context.get("message", ""),
               "profile": context.get("profile", {}), "conversation": context.get("conversation", []),
               "prior_results": context.get("prior", {})}
    out = tool_agent.run(actor, prompts.GUIDANCE, payload, tools.executor(actor), max_rounds=MAX_ROUNDS)
    return CapabilityResult(capability="guidance", text=out.reply or "Could you tell me a bit more about your goal?",
                            data={"tools": [e["name"] for e in out.tool_events]})
