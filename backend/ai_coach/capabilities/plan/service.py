"""The candidate's plan in motion - everything after a roadmap is made. All deterministic (no model call):

    week(n) / start_week   this week's tasks and focus sessions; "Start week 1" sets the plan's start date
    set_task               done (with an optional proof link), todo, skipped
    block_task             a task that needs someone else is blocked: fallback micro-tasks, one added to the week
    lighten / apply        the smarter "make it lighter" (lighten.py): preview options, then apply the chosen one
    build_calendar / ics   45-60 minute focus sessions matched to the candidate's days and time; an .ics file
    readiness              how each open proof item moves alignment with the target roles (readiness.py)
    benchmarks             pay bands and hiring expectations for the target role, tied to the plan's stages
    run                    the chat capability `plan_update`: one of the above on the candidate's latest plan
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from django.db import transaction

from ai_coach.capabilities.plan import calendar, fallbacks, intake, lighten, readiness, scheduling
from ai_coach.domain.entities import CapabilityResult, Card
from ai_coach.models import CalendarBlock, Roadmap, RoadmapTask
from platform_core.errors import Conflict, NotFound, ValidationFailed
from platform_core.host import market
from platform_core.security.actor import ActorRef, user_id


# ---- reading ------------------------------------------------------------------------------------------------------
def latest(actor: ActorRef) -> Roadmap | None:
    return Roadmap.objects.filter(user_id=user_id(actor)).order_by("-created_at").first()


def _tasks(r: Roadmap) -> list[dict[str, Any]]:
    from ai_coach.capabilities.roadmap.service import task_dict

    return [task_dict(t) for t in r.tasks.all()]


def current_week(r: Roadmap, today: dt.date | None = None) -> int:
    if r.started_on is None:
        return 1
    return max(1, ((today or dt.date.today()) - r.started_on).days // 7 + 1)


def target_week(r: Roadmap) -> int | None:
    if r.target_date is None:
        return None
    start = r.started_on or r.created_at.date()
    return max(1, (r.target_date - start).days // 7)


def target_roles(actor: ActorRef, goal: str, gaps: list[dict[str, Any]], profile: dict[str, Any]) -> list[
        dict[str, Any]]:
    """The roles readiness is measured against: the goal itself (its recruiter-ranked gaps plus what its postings
    ask for) and up to two related titles from open jobs (their postings' requirements)."""
    names = [g["name"] for g in gaps]
    d = market.demand(actor, goal, extra_terms=names)
    reqs: dict[str, float] = {readiness.key(g["name"]): float(g.get("weight") or 0.5) for g in gaps}
    for s in d.skills:
        if s.share >= 0.3:
            reqs[s.name] = max(reqs.get(s.name, 0), round(s.share * 0.8, 3))
    labels = {readiness.key(g["name"]): g["name"] for g in gaps}
    roles = [{"title": goal, "requirements": [{"name": labels.get(k, k), "weight": w} for k, w in reqs.items()]}]
    for title in [t for t in d.titles if t.lower() != goal.lower()][:2]:
        other = market.demand(actor, title, extra_terms=names)
        rq = [{"name": labels.get(s.name, s.name), "weight": s.share} for s in other.skills if s.share >= 0.3]
        if rq:
            roles.append({"title": title, "requirements": rq})
    return [r for r in roles if r["requirements"]]


def week(actor: ActorRef, r: Roadmap, n: int) -> dict[str, Any]:
    if n < 1 or n > max(r.weeks, 1) + 8:
        raise ValidationFailed(f"Week {n} is outside this plan.")
    tasks = [t for t in _tasks(r) if t["week"] == n]
    blocks = [block_dict(b) for b in r.blocks.filter(week=n)]
    stage = r.steps.filter(week_start__lte=n, week_end__gte=n).order_by("order").first()
    todo = [t for t in tasks if t["status"] == "todo"]
    return {"roadmap_id": str(r.pk), "goal": r.goal, "week": n, "of": r.weeks, "current_week": current_week(r),
            "stage": {"title": stage.title, "label": scheduling.week_label(stage.week_start, stage.week_end),
                      "milestone": stage.milestone} if stage else None,
            "tasks": tasks, "minutes_planned": sum(t["minutes"] for t in todo),
            "done": sum(t["status"] == "done" for t in tasks), "sessions": blocks,
            "focus": next((t["title"] for t in todo if t["kind"] == "proof"), todo[0]["title"] if todo else "")}


def block_dict(b: CalendarBlock) -> dict[str, Any]:
    return {"id": str(b.pk), "week": b.week, "starts_at": b.starts_at, "minutes": b.minutes, "title": b.title,
            "task_ids": b.task_ids}


# ---- changing -----------------------------------------------------------------------------------------------------
def start_week(actor: ActorRef, r: Roadmap, n: int = 1) -> dict[str, Any]:
    """Week n begins today: the plan's start date is set so that today falls in week n (once, for week 1), and the
    week's focus sessions are scheduled if they aren't yet."""
    if r.started_on is None:
        r.started_on = dt.date.today() - dt.timedelta(weeks=n - 1)
        r.save(update_fields=["started_on", "updated_at"])
    if not r.blocks.filter(week=n).exists():
        build_calendar(actor, r, weeks=[n])
    return week(actor, r, n)


def _task(r: Roadmap, task_id: str) -> RoadmapTask:
    t = r.tasks.filter(pk=task_id).first()
    if t is None:
        raise NotFound()
    return t


def set_task(actor: ActorRef, r: Roadmap, task_id: str, status: str, note: str = "") -> dict[str, Any]:
    if status not in ("todo", "done", "skipped"):
        raise ValidationFailed("status is todo, done or skipped")
    t = _task(r, task_id)
    t.status, t.note = status, (note or t.note)[:300]
    t.save(update_fields=["status", "note", "updated_at"])
    _sync_steps(r)
    from ai_coach.capabilities.roadmap.service import task_dict

    return task_dict(t)


def _sync_steps(r: Roadmap) -> None:
    """A stage is done when all its tasks are done or skipped, in progress when any is."""
    for step in r.steps.all():
        states = [t.status for t in step.tasks.all()]
        if not states:
            continue
        status = "done" if all(s in ("done", "skipped") for s in states) else \
            "in_progress" if any(s == "done" for s in states) else "todo"
        if step.status != status:
            step.status = status
            step.save(update_fields=["status", "updated_at"])


def block_task(actor: ActorRef, r: Roadmap, task_id: str, choice: int = 0) -> dict[str, Any]:
    """The task can't happen (no crit partner, shadowing fell through): mark it blocked and put a 20-30 minute solo
    task in the same week instead. Blocking it again returns the same stand-in."""
    from ai_coach.capabilities.roadmap.service import task_dict

    t = _task(r, task_id)
    options = fallbacks.for_task(t.title)
    existing = t.fallbacks.first()
    if existing is None:
        pick = options[min(max(choice, 0), len(options) - 1)]
        with transaction.atomic():
            t.status, t.note = RoadmapTask.Status.BLOCKED, "blocked - a solo stand-in was added"
            t.save(update_fields=["status", "note", "updated_at"])
            existing = RoadmapTask.objects.create(
                roadmap=r, step=t.step, order=t.order, week=t.week, title=pick["title"], kind="practice",
                minutes=pick["minutes"], skills=t.skills, leverage="medium", note=pick["how"][:300], replaces=t)
    return {"blocked": task_dict(t), "added": task_dict(existing), "options": options}


def lighten_preview(actor: ActorRef, r: Roadmap) -> dict[str, Any]:
    return lighten.options(_tasks(r), current_week=current_week(r), hours_band=r.hours_band or "4-6",
                           target_week=target_week(r))


def lighten_apply(actor: ActorRef, r: Roadmap, option_id: str) -> dict[str, Any]:
    preview = lighten_preview(actor, r)
    option = next((o for o in preview["options"] if o["id"] == option_id), None)
    if option is None:
        raise Conflict("That option no longer applies - look at the new preview.")
    with transaction.atomic():
        for c in option["changes"]:
            t = r.tasks.get(pk=c["task_id"])
            if c["action"] == "move":
                t.week, t.note = c["to_week"], c["reason"][:300]
                t.save(update_fields=["week", "note", "updated_at"])
            else:
                t.status, t.note = RoadmapTask.Status.SKIPPED, c["reason"][:300]
                t.save(update_fields=["status", "note", "updated_at"])
        if option.get("hours_band"):
            r.hours_band = option["hours_band"]
            r.hours_per_week = int(intake.HOURS[r.hours_band] + 0.5)
        r.weeks = option["new_end_week"]
        r.feasible = option["fits_target"]
        r.save(update_fields=["hours_band", "hours_per_week", "weeks", "feasible", "updated_at"])
        for step in r.steps.all():
            weeks = [t.week for t in step.tasks.exclude(status="skipped")]
            if weeks:
                step.week_start, step.week_end = min(weeks), max(weeks)
                step.save(update_fields=["week_start", "week_end", "updated_at"])
        _sync_steps(r)
        if r.blocks.exists():  # re-plan the sessions from this week on
            build_calendar(actor, r, weeks=list(range(current_week(r), r.weeks + 1)))
    return {"applied": option["id"], "summary": option["summary"], "new_end_week": option["new_end_week"]}


# ---- calendar -----------------------------------------------------------------------------------------------------
def build_calendar(actor: ActorRef, r: Roadmap, weeks: list[int] | None = None) -> list[dict[str, Any]]:
    """Focus sessions for the given weeks (default: all), replacing what was scheduled there."""
    prefs = intake.as_dict(intake.get(actor)) or {"days": intake.DEFAULT_DAYS[r.hours_band or "4-6"],
                                                   "time_of_day": "evening", "timezone": "Asia/Kolkata"}
    start = r.started_on or _next_monday()
    tasks = [t for t in _tasks(r) if t["status"] == "todo"]
    wanted = sorted(set(weeks or {t["week"] for t in tasks}))
    with transaction.atomic():
        r.blocks.filter(week__in=wanted).delete()
        made = []
        for w in wanted:
            sessions = calendar.sessions_for_week([t for t in tasks if t["week"] == w])
            for s in calendar.schedule(w, sessions, plan_start=start, days=prefs["days"],
                                       time_of_day=prefs["time_of_day"], timezone=prefs["timezone"]):
                made.append(CalendarBlock.objects.create(roadmap=r, week=w, starts_at=s["starts_at"],
                                                         minutes=s["minutes"], title=s["title"],
                                                         task_ids=s["task_ids"]))
    return [block_dict(b) for b in made]


def _next_monday(today: dt.date | None = None) -> dt.date:
    today = today or dt.date.today()
    return today + dt.timedelta(days=(7 - today.weekday()) % 7 or 7)


def ics(actor: ActorRef, r: Roadmap) -> str:
    if not r.blocks.exists():
        build_calendar(actor, r)
    blocks = [{"id": str(b.pk), "starts_at": b.starts_at, "minutes": b.minutes, "title": b.title,
               "description": f"{r.goal} - week {b.week}"} for b in r.blocks.all()]
    return calendar.ics(f"Plan: {r.goal}", blocks)


# ---- readiness and market -----------------------------------------------------------------------------------------
def readiness_preview(actor: ActorRef, r: Roadmap, profile: dict[str, Any]) -> dict[str, Any]:
    tasks = _tasks(r)
    roles = r.target_roles or [{"title": r.goal, "requirements": [
        {"name": s, "weight": 1.0} for s in sorted({s for t in tasks for s in t["skills"]})]}]
    out = readiness.preview(roles, profile.get("skills", []), tasks)
    return {"roadmap_id": str(r.pk), "goal": r.goal, **out}


def benchmarks(actor: ActorRef, r: Roadmap | None, role: str, profile: dict[str, Any]) -> dict[str, Any]:
    """Pay bands now and at the target role, what postings expect, and - with a plan - which stage covers which of
    those expectations ("by Wk 6-8 you cover 3 of the 5 skills most postings ask for")."""
    years = int(profile.get("years_experience") or 0) or None
    location = profile.get("location") or None
    target = market.benchmark(actor, role, location, years)
    current_role = profile.get("current_role") or ""
    now = market.benchmark(actor, current_role, location, years) if current_role else None
    demand = market.demand(actor, role, extra_terms=[g["name"] for g in (r.gaps if r else [])])
    asks = [s for s in demand.skills if s.share >= 0.3][:8]
    milestones = []
    if r is not None:
        covered: set[str] = set()
        for step in r.steps.all():
            step_skills = {readiness.key(s) for t in step.tasks.all() for s in t.skills}
            new = [a.name for a in asks if readiness.key(a.name) in step_skills and a.name not in covered]
            covered |= set(new)
            if new:
                milestones.append({"label": scheduling.week_label(step.week_start, step.week_end),
                                   "stage": step.title, "meets": new, "covered": len(covered), "of": len(asks)})
    return {"role": role, "pay": {"target": target.model_dump(), "current": now.model_dump() if now else None},
            "expectations": {"postings": demand.postings, "median_years": demand.median_years,
                             "skills": [a.model_dump() for a in asks]},
            "milestones": milestones,
            "note": "Sample pay data (standalone)." if target.source == "sample" else ""}


# ---- the chat capability ------------------------------------------------------------------------------------------
PLAN_ACTIONS = ("week", "start_week", "lighten", "calendar", "readiness", "benchmarks")


def run(actor: ActorRef, args: dict[str, Any], context: dict[str, Any]) -> CapabilityResult:
    action = str(args.get("action") or "week")
    profile = context.get("profile", {})
    if action == "benchmarks" and args.get("role"):
        data = benchmarks(actor, None, str(args["role"]), profile)
        return CapabilityResult(capability="plan_update", text=_bench_text(data),
                                cards=[Card(type="benchmarks", data=data)])
    r = latest(actor)
    if r is None or not r.tasks.exists():
        return CapabilityResult(capability="plan_update", status="needs_info",
                                text="You don't have a plan yet - tell me the role or skill and I'll build one.")
    if action not in PLAN_ACTIONS:
        action = "week"
    if action in ("week", "start_week"):
        n = int(args.get("week") or current_week(r))
        data = start_week(actor, r, n) if action == "start_week" or r.started_on is None else week(actor, r, n)
        return CapabilityResult(capability="plan_update", text=_week_text(data), cards=[Card(type="week", data=data)])
    if action == "lighten":
        data = {"roadmap_id": str(r.pk), **lighten_preview(actor, r)}
        text = ("Here are lighter versions of your plan - nothing changes until you pick one."
                if data["options"] else "Your plan is already as light as it can be without dropping proof.")
        return CapabilityResult(capability="plan_update", text=text, cards=[Card(type="lighten", data=data)])
    if action == "calendar":
        blocks = build_calendar(actor, r)
        data = {"roadmap_id": str(r.pk), "sessions": blocks[:12], "count": len(blocks),
                "ics_url": f"/api/v1/coach/roadmaps/{r.pk}/calendar.ics"}
        return CapabilityResult(capability="plan_update", text=f"I've split your plan into {len(blocks)} focus "
                                "sessions of 45-60 minutes. Download the calendar file to add them.",
                                cards=[Card(type="calendar", data=data)])
    if action == "readiness":
        data = readiness_preview(actor, r, profile)
        return CapabilityResult(capability="plan_update", text=_readiness_text(data),
                                cards=[Card(type="readiness", data=data)])
    data = benchmarks(actor, r, r.goal, profile)
    return CapabilityResult(capability="plan_update", text=_bench_text(data), cards=[Card(type="benchmarks",
                                                                                          data=data)])


def _week_text(d: dict[str, Any]) -> str:
    stage = f" ({d['stage']['label']}: {d['stage']['title']})" if d["stage"] else ""
    return (f"Week {d['week']} of {d['of']}{stage}: {len(d['tasks'])} task{'s' if len(d['tasks']) != 1 else ''}, "
            f"about {d['minutes_planned'] // 60} h {d['minutes_planned'] % 60} min."
            + (f" Focus: {d['focus']}." if d["focus"] else ""))


def _readiness_text(d: dict[str, Any]) -> str:
    if not d["roles"]:
        return "I need a target role to measure readiness against."
    main = d["roles"][0]
    best = d["items"][0] if d["items"] else None
    text = f"You're about {main['alignment']:.0f}% aligned with {main['title']} today."
    if best:
        text += f" The biggest move: **{best['title']}** (+{best['best_delta']:.0f} points)."
    return text


def _bench_text(d: dict[str, Any]) -> str:
    t = d["pay"]["target"]
    if t["estimate_only"] or t["p50"] is None:
        pay = "there isn't enough pay data for this role yet"
    else:
        lakh = 100000
        pay = (f"the median is about ₹{t['p50'] / lakh:.1f} L a year "
               f"(₹{t['p25'] / lakh:.1f}-{t['p75'] / lakh:.1f} L)")
    e = d["expectations"]
    asks = ", ".join(s["name"] for s in e["skills"][:4])
    return (f"For {d['role']}, {pay}." + (f" Postings most often ask for {asks}." if asks else "")
            + (f" {d['note']}" if d["note"] else ""))
