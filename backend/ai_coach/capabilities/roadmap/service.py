"""Roadmap generation: a bounded model call (no agent), then deterministic scheduling, feasibility and catalog
resources. Used by the Coach graph and by the standalone roadmap endpoint alike."""

from __future__ import annotations

from typing import Any

from django.db import transaction

from ai_coach import prompts
from ai_coach.capabilities.roadmap import validators
from ai_coach.capabilities.roadmap.schemas import RoadmapArgs, RoadmapOut
from ai_coach.domain.entities import CapabilityResult, Card
from ai_coach.models import Roadmap, RoadmapStep
from platform_core.host import billing
from platform_core.llm import gateway as ai
from platform_core.security.actor import ActorRef, user_id


def roadmap_dict(r: Roadmap) -> dict[str, Any]:
    steps = list(r.steps.all())
    return {"id": str(r.pk), "goal": r.goal, "goal_type": r.goal_type, "current_level": r.current_level,
            "hours_per_week": r.hours_per_week, "target_date": r.target_date, "total_hours": r.total_hours,
            "weeks": r.weeks, "feasible": r.feasible, "note": r.note,
            "progress": {"done": sum(s.status in ("done", "skipped") for s in steps), "total": len(steps)},
            "steps": [{"id": str(s.pk), "order": s.order, "title": s.title, "objective": s.objective,
                       "est_hours": s.est_hours, "weeks": [s.week_start, s.week_end], "subtopics": s.subtopics,
                       "milestone": s.milestone, "resources": s.resources, "status": s.status} for s in steps]}


def create(actor: ActorRef, args: RoadmapArgs, profile: dict[str, Any]) -> Roadmap:
    weeks_free = validators.weeks_available(args)
    payload = {**args.model_dump(mode="json"), "weeks_available": weeks_free, "profile": profile}
    with billing.reserve(actor, "roadmap"):
        out = ai.generate(actor, prompts.ROADMAP, payload, RoadmapOut)
        steps = validators.schedule(out, args.hours_per_week)
        total = sum(s["est_hours"] for s in steps)
        weeks = steps[-1]["week_end"] if steps else 0
        feasible = weeks_free is None or weeks <= weeks_free
        note = out.note if feasible else (f"This plan needs about {weeks} weeks at {args.hours_per_week} h/week; "
                                          f"you have {weeks_free}. Add hours or move the date.")
        with transaction.atomic():
            r = Roadmap.objects.create(user_id=user_id(actor), goal=args.goal, goal_type=args.goal_type,
                                       current_level=args.current_level, hours_per_week=args.hours_per_week,
                                       target_date=args.target_date, total_hours=round(total, 1), weeks=weeks,
                                       feasible=feasible, note=note[:300])
            for s in steps:
                RoadmapStep.objects.create(
                    roadmap=r, order=s["order"], title=s["title"], objective=s["objective"], est_hours=s["est_hours"],
                    week_start=s["week_start"], week_end=s["week_end"], subtopics=s["subtopics"],
                    milestone=s["milestone"],
                    resources=validators.resources_for(s["skills"], args.goal, args.current_level))
    return r


def run(actor: ActorRef, args: dict[str, Any], context: dict[str, Any]) -> CapabilityResult:
    """The Coach graph's entry: ask for the goal when it is missing instead of guessing."""
    if not str(args.get("goal", "")).strip():
        return CapabilityResult(capability="roadmap", status="needs_info",
                                text="What should the roadmap be for (a skill, role or certification), and how "
                                     "many hours a week can you give it?")
    r = create(actor, RoadmapArgs.model_validate(args), context.get("profile", {}))
    d = roadmap_dict(r)
    when = f" by {r.target_date}" if r.target_date else ""
    text = (f"Here is your roadmap for **{r.goal}**: {len(d['steps'])} steps, about {r.total_hours:.0f} hours over "
            f"{r.weeks} weeks at {r.hours_per_week} h/week{when}.")
    if not r.feasible:
        text += f" {r.note}"
    return CapabilityResult(capability="roadmap", text=text, cards=[Card(type="roadmap", data=d)],
                            data={"roadmap_id": str(r.pk), "goal": r.goal, "weeks": r.weeks})
