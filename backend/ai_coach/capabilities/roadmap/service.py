"""Roadmap generation: a bounded model call (no agent), then deterministic scheduling, feasibility and catalog
resources. Used by the Coach graph and by the standalone roadmap endpoint alike.

A roadmap is also the candidate's multi-week plan (capabilities/plan): the intake answers set its pace and target,
its stages get week ranges ("Wk 1-3"), each stage has concrete tasks placed week by week, and it carries the ranked
gaps and target roles that readiness is measured against."""

from __future__ import annotations

import datetime as dt
import math
from typing import Any

from django.db import transaction

from ai_coach import prompts
from ai_coach.capabilities.plan import intake, scheduling
from ai_coach.capabilities.roadmap import validators
from ai_coach.capabilities.roadmap.schemas import RoadmapArgs, RoadmapOut
from ai_coach.domain.entities import CapabilityResult, Card
from ai_coach.models import Roadmap, RoadmapStep, RoadmapTask
from platform_core.host import billing
from platform_core.llm import gateway as ai
from platform_core.security.actor import ActorRef, user_id

ACTIONS = [{"id": "start_week", "label": "Start week 1"}, {"id": "lighten", "label": "Make it lighter"},
           {"id": "calendar", "label": "Add it to my calendar"}, {"id": "readiness", "label": "Readiness impact"},
           {"id": "benchmarks", "label": "Pay & expectations"}]


def task_dict(t: RoadmapTask) -> dict[str, Any]:
    return {"id": str(t.pk), "step_id": str(t.step_id), "order": t.order, "week": t.week, "title": t.title,
            "kind": t.kind, "minutes": t.minutes, "skills": t.skills, "leverage": t.leverage,
            "needs_others": t.needs_others, "artifact": t.artifact, "status": t.status, "note": t.note,
            "replaces": str(t.replaces_id) if t.replaces_id else None}


def roadmap_dict(r: Roadmap) -> dict[str, Any]:
    steps = list(r.steps.all())
    tasks = [task_dict(t) for t in r.tasks.all()]
    by_step: dict[str, list[dict[str, Any]]] = {}
    for t in tasks:
        by_step.setdefault(t["step_id"], []).append(t)
    started = r.started_on is not None
    days = _days(r, tasks)
    labels: dict[str, str] = {}
    if days:
        for st in steps:
            mine = [days[t["id"]] for t in by_step.get(str(st.pk), []) if t["id"] in days]
            if mine:
                labels[str(st.pk)] = scheduling.day_label(min(a for a, _ in mine), max(b for _, b in mine))
        for t in tasks:
            t["day"], t["day_end"] = days.get(t["id"], (None, None))
    return {"id": str(r.pk), "unit": "day" if days else "week",
            "days": max((b for _, b in days.values()), default=0) if days else None,
            "goal": r.goal, "goal_type": r.goal_type, "current_level": r.current_level,
            "hours_per_week": r.hours_per_week, "hours_band": r.hours_band or None, "readiness": r.readiness or None,
            "target_date": r.target_date, "started_on": r.started_on, "total_hours": r.total_hours,
            "weeks": r.weeks, "feasible": r.feasible, "note": r.note, "gaps": r.gaps,
            "progress": {"done": sum(s.status in ("done", "skipped") for s in steps), "total": len(steps),
                         "tasks_done": sum(t["status"] == "done" for t in tasks), "tasks_total": len(tasks)},
            "actions": [a if a["id"] != "start_week" or not started else {**a, "label": "This week"}
                        for a in ACTIONS] if tasks else [],
            "steps": [{"id": str(s.pk), "order": s.order, "title": s.title, "objective": s.objective,
                       "est_hours": s.est_hours, "weeks": [s.week_start, s.week_end],
                       "label": labels.get(str(s.pk)) or scheduling.week_label(s.week_start, s.week_end),
                       "subtopics": s.subtopics,
                       "milestone": s.milestone, "resources": s.resources, "status": s.status,
                       "tasks": by_step.get(str(s.pk), [])} for s in steps]}


def _days(r: Roadmap, tasks: list[dict[str, Any]]) -> dict[str, tuple[int, int]]:
    """For a plan due within SHORT_PLAN_DAYS of when it was made (an interview next week): the days each open task
    falls on, in plan order. Empty for longer plans, which stay in weeks."""
    if r.target_date is None:
        return {}
    made = r.created_at.date() if r.created_at else dt.date.today()
    if (r.target_date - made).days > scheduling.SHORT_PLAN_DAYS:
        return {}
    todo = sorted((t for t in tasks if t["status"] != "skipped"), key=lambda t: (t["week"], t["order"]))
    spans = scheduling.days_for([t["minutes"] for t in todo], r.hours_per_week)
    return {t["id"]: span for t, span in zip(todo, spans, strict=True)}


def _pace(args: RoadmapArgs) -> tuple[RoadmapArgs, float]:
    """The intake answers decide hours_per_week and target_date when given; the float is the weekly hours to plan
    with (2.5 for the 2-3 band)."""
    if args.hours_band:
        hours = intake.HOURS[args.hours_band]
        args = args.model_copy(update={"hours_per_week": math.ceil(hours)})
    else:
        hours = float(args.hours_per_week)
    if args.readiness:
        args = args.model_copy(update={"target_date": intake.target_date(args.readiness)})
    return args, hours


def create(actor: ActorRef, args: RoadmapArgs, profile: dict[str, Any],
           gaps: list[dict[str, Any]] | None = None) -> Roadmap:
    from ai_coach.capabilities.plan import service as plan  # plan reads roadmaps too

    args, hours = _pace(args)
    weeks_free = validators.weeks_available(args)
    days_free = validators.days_available(args)
    payload = {**args.model_dump(mode="json"), "weeks_available": weeks_free, "days_available": days_free,
               "today": dt.date.today().isoformat(), "profile": profile,
               "priority_gaps": [{"name": g["name"], "priority": g.get("priority")} for g in (gaps or [])][:6]}
    with billing.reserve(actor, "roadmap"):
        out = ai.generate(actor, prompts.ROADMAP, payload, RoadmapOut)
        steps = [{**s.model_dump(), "order": i} for i, s in enumerate(out.steps, start=1)]
        for s in steps:
            s["title"], s["tasks"] = s["title"][:200], scheduling.tasks_for(s, hours)
            s["est_hours"] = round(sum(t["minutes"] for t in s["tasks"]) / 60, 1) or s["est_hours"]
        steps = scheduling.place(steps, hours)
        total = sum(s["est_hours"] for s in steps)
        weeks = steps[-1]["week_end"] if steps else 0
        # hours, not whole weeks: 10 days is 1 week by floor and 2 by ceiling, and either would misjudge a short plan
        free_hours = None if days_free is None else days_free * hours / 7
        feasible = free_hours is None or total <= free_hours * 1.05 + 0.5
        note = out.note if feasible else (
            f"This plan needs about {total:.0f} hours; at {args.hours_per_week} h/week you have about "
            f"{free_hours:.0f} before {args.target_date}. Add hours, move the date, or make it lighter.")
        roles = plan.target_roles(actor, args.role or args.goal, gaps or [], profile) \
            if args.goal_type in ("role", "preparation") else []
        with transaction.atomic():
            r = Roadmap.objects.create(user_id=user_id(actor), goal=args.goal, goal_type=args.goal_type,
                                       current_level=args.current_level, hours_per_week=args.hours_per_week,
                                       target_date=args.target_date, total_hours=round(total, 1), weeks=weeks,
                                       feasible=feasible, note=note[:300], prompt_version="v2",
                                       hours_band=args.hours_band or intake.band_for_hours(hours),
                                       readiness=args.readiness or "", gaps=gaps or [], target_roles=roles)
            n = 0
            for s in steps:
                step = RoadmapStep.objects.create(
                    roadmap=r, order=s["order"], title=s["title"], objective=s["objective"], est_hours=s["est_hours"],
                    week_start=s["week_start"], week_end=s["week_end"], subtopics=s["subtopics"],
                    milestone=s["milestone"],
                    resources=validators.resources_for(s["skills"], args.goal, args.current_level))
                for t in s["tasks"]:
                    n += 1
                    RoadmapTask.objects.create(roadmap=r, step=step, order=n, week=t["week"], title=t["title"],
                                               kind=t["kind"], minutes=t["minutes"], skills=t["skills"],
                                               leverage=t["leverage"], needs_others=t["needs_others"],
                                               artifact=t["artifact"])
    return r


def _same_role(a: str, b: str) -> bool:
    a, b = a.strip().lower(), b.strip().lower()
    return bool(a and b) and (a in b or b in a)


def _parse_date(value: Any) -> dt.date | None:
    try:
        return dt.date.fromisoformat(str(value)) if value else None
    except ValueError:
        return None


def run(actor: ActorRef, args: dict[str, Any], context: dict[str, Any]) -> CapabilityResult:
    """The Coach graph's entry. The goal comes from the request, else the role it names, else the gaps ranked
    this turn or last shown in the conversation ("build the roadmap around it"); only with none of those does it
    ask. The intake questions (hours a week, target readiness) are asked once - later plans reuse the answers -
    and not at all for a deadline under a month away (an interview next week), which assumes daily study."""
    profile = context.get("profile", {})
    now = (context.get("prior", {}).get("skill_gaps") or {})
    earlier = context.get("earlier_gaps") or {}
    role = str(args.get("role") or now.get("role") or "").strip()
    company = str(args.get("company") or "").strip()
    goal = str(args.get("goal", "")).strip()
    if not goal:
        role = role or str(earlier.get("role") or profile.get("target_role") or "").strip()
        goal = f"{company} {role} interview" if role and company else role
        args = {**args, "goal": goal, "goal_type": args.get("goal_type") or ("preparation" if company else "role")}
    if not goal:
        return CapabilityResult(capability="roadmap", status="needs_info",
                                text="What should the roadmap be for - a skill, a role or a certification?")
    args = {**args, "role": role} if role else args
    goal_type = args.get("goal_type") or "skill"
    assumed = ""
    if not any(args.get(k) for k in ("hours_per_week", "hours_band")):
        prefs = intake.get(actor)
        due = _parse_date(args.get("target_date"))
        days = (due - dt.date.today()).days if due else None
        if prefs is not None:
            args = {**args, "hours_band": prefs.hours_band}
            if not args.get("target_date"):
                args["readiness"] = prefs.readiness
        elif days is not None and 0 < days <= 30:
            hours = 14 if days <= 14 else 10
            args = {**args, "hours_per_week": hours}
            assumed = f" I planned on about {hours} hours a week; tell me your real hours and I'll resize it."
        else:
            data = intake.card(goal, goal_type)
            return CapabilityResult(capability="roadmap", status="needs_info", text=data["question"],
                                    cards=[Card(type="intake", data=data)])
    gaps = now.get("gaps") or []
    if not gaps and earlier.get("gaps") and (_same_role(earlier.get("role", ""), role)
                                             or _same_role(earlier.get("role", ""), goal) or not role):
        gaps = earlier["gaps"]
    r = create(actor, RoadmapArgs.model_validate(args), profile, gaps=gaps)
    out = result(r)
    if not assumed and out.cards[0].data.get("unit") == "day":
        assumed = " Tell me if you have more or less time each day and I'll resize it."
    out.text += assumed
    return out


def result(r: Roadmap) -> CapabilityResult:
    d = roadmap_dict(r)
    when = f" by {r.target_date}" if r.target_date else ""
    n = len(d["steps"])
    stages = ", ".join(f"{s['label']}: {s['title']}" for s in d["steps"][:3])
    if d["unit"] == "day":
        daily = r.hours_per_week / 7
        pace = f"about {daily:.0f} h a day" if daily >= 1 else f"about {daily * 60:.0f} min a day"
        made = r.created_at.date() if r.created_at else dt.date.today()
        left = max(d["days"], (r.target_date - made).days) if r.target_date else d["days"]
        span = f"{left}-day plan"
    else:
        left = 0
        pace, span = f"{r.hours_per_week} h/week", f"{r.weeks}-week plan"
    text = (f"Here is your {span} for **{r.goal}**: {n} stage{'s' if n != 1 else ''}, about "
            f"{r.total_hours:.0f} hours at {pace}{when}. {stages}"
            f"{'...' if n > 3 else '.'}")
    if d["unit"] == "day" and left - d["days"] >= 2:
        text += (f" The work takes about {d['days']} days, which leaves {left - d['days']} for revision and a "
                 f"second mock.")
    if r.gaps:
        text += " It starts with your top gaps: " + ", ".join(g["name"] for g in r.gaps[:3]) + "."
    if not r.feasible:
        text += f" {r.note}"
    return CapabilityResult(capability="roadmap", text=text, cards=[Card(type="roadmap", data=d)],
                            data={"roadmap_id": str(r.pk), "goal": r.goal, "weeks": r.weeks})
