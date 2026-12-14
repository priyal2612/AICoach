"""Deterministic checks on a model-written roadmap: the schedule is computed here (weeks from hours), feasibility
against the target date is decided here, and resources come only from the verified catalog."""

from __future__ import annotations

import datetime as dt
import math
from typing import Any

from ai_coach.capabilities.roadmap.schemas import RoadmapArgs, RoadmapOut
from ai_coach.models import CatalogResource
from platform_core.host import skills


def days_available(args: RoadmapArgs, today: dt.date | None = None) -> int | None:
    if args.target_date is None:
        return None
    return max(1, (args.target_date - (today or dt.date.today())).days)


def weeks_available(args: RoadmapArgs, today: dt.date | None = None) -> int | None:
    if args.target_date is None:
        return None
    days = (args.target_date - (today or dt.date.today())).days
    return max(1, math.floor(days / 7))


def schedule(out: RoadmapOut, hours_per_week: int) -> list[dict[str, Any]]:
    """Lay the steps out week by week at the candidate's weekly hours."""
    steps, spent = [], 0.0
    for i, s in enumerate(out.steps, start=1):
        start = math.floor(spent / hours_per_week) + 1
        spent += s.est_hours
        end = max(start, math.ceil(spent / hours_per_week))
        steps.append({"order": i, "title": s.title[:200], "objective": s.objective, "est_hours": round(s.est_hours, 1),
                      "subtopics": s.subtopics, "milestone": s.milestone, "week_start": start, "week_end": end,
                      "skills": s.skills})
    return steps


def resources_for(step_skills: list[str], goal: str, level: str, limit: int = 3) -> list[dict[str, Any]]:
    """Catalog entries whose tags match the step's skills (or the goal). Model-written links are never used."""
    tags = {skills.normalize(s) or s.lower().strip() for s in [*step_skills, goal] if s}
    found: list[CatalogResource] = []
    for tag in tags:
        found += list(CatalogResource.objects.filter(skill_tags__icontains=f",{tag},").exclude(verified_at=None))
    unique = {r.pk: r for r in found}.values()
    ranked = sorted(unique, key=lambda r: (r.level != level, r.est_hours))
    return [{"id": str(r.pk), "title": r.title, "url": r.url, "type": r.type, "provider": r.provider,
             "cost": r.cost} for r in ranked[:limit]]
