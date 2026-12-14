"""The router: the model proposes a plan (which capabilities, in which mode); validate() turns it into one the
application accepts - only known capabilities, at most MAX_STEPS, one interview launch, dependent steps in order,
and parallel only for independent steps (domain/policies.py)."""

from __future__ import annotations

import json
from typing import Any, Literal

from pydantic import BaseModel, Field

from ai_coach.domain import policies

Mode = Literal["single", "sequential", "parallel", "clarify"]


class PlanStep(BaseModel):
    capability: Literal["guidance", "roadmap", "interview_qna", "resume_checker", "resume_builder",
                        "interview_launch", "skill_gaps", "artifact", "outreach", "drill", "plan_update"]
    instruction: str = Field(default="", max_length=400)
    args_json: str = Field(default="{}", description="the capability's arguments as one JSON object")


class RoutePlan(BaseModel):
    mode: Mode
    steps: list[PlanStep] = Field(default=[], max_length=5)
    clarification: str = Field(default="", max_length=300)


def _args(step: PlanStep) -> dict[str, Any]:
    try:
        value = json.loads(step.args_json or "{}")
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def validate(plan: RoutePlan) -> dict[str, Any]:
    """The plan the graph runs: {mode, steps: [{capability, instruction, args}], clarification}."""
    if plan.mode == "clarify" and plan.clarification.strip():
        return {"mode": "clarify", "steps": [], "clarification": plan.clarification.strip()}
    steps: list[dict[str, Any]] = []
    seen: set[str] = set()
    for s in plan.steps:
        if s.capability in seen or s.capability not in policies.CAPABILITIES:
            continue  # one run of each capability per turn
        seen.add(s.capability)
        steps.append({"capability": s.capability, "instruction": s.instruction, "args": _args(s)})
    steps = steps[: policies.MAX_STEPS]
    if not steps:
        steps = [{"capability": "guidance", "instruction": "", "args": {}}]
    # dependency order: a capability runs after those whose results it reads
    steps.sort(key=lambda s: len(policies.DEPENDS_ON.get(s["capability"], set()) & seen))
    names = [s["capability"] for s in steps]
    if len(steps) == 1:
        mode = "single"
    elif plan.mode == "parallel" and policies.can_run_in_parallel(names):
        mode = "parallel"
    else:
        mode = "sequential"
    return {"mode": mode, "steps": steps, "clarification": ""}
