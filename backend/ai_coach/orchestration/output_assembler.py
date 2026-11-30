"""Turns capability results into the reply - deterministic, no model call: their texts in order, their cards, and
the clarification question when the router asked for one."""

from __future__ import annotations

from typing import Any

from ai_coach.domain.entities import CapabilityResult, Card


def assemble(state: dict[str, Any], since: int = 0) -> tuple[str, list[Card], list[str]]:
    plan = state.get("plan") or {}
    if plan.get("mode") == "clarify":
        return plan.get("clarification", ""), [], []
    results = [CapabilityResult.model_validate(r) for r in state.get("results", [])[since:]]
    order = {s["capability"]: i for i, s in enumerate(plan.get("steps", []))}
    results.sort(key=lambda r: order.get(r.capability, 99))
    text = "\n\n".join(r.text for r in results if r.text.strip())
    cards = [c for r in results for c in r.cards]
    return text or "Could you tell me a bit more about what you need?", cards, [r.capability for r in results]
