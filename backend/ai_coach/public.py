"""AI Coach's public interface for other modules (import-linter: modules talk through public.py only). Every
function takes the acting ActorRef first and returns plain JSON-ready dicts, so a host page, a dashboard widget, a
notification or another app can use one piece of the Coach without the chat.

    active_roadmaps / current_plan / this_week      the candidate's plan and where they are in it
    readiness / benchmarks                          how ready they are for the target role; pay and expectations
    skill_gaps / artifact_outline / outreach_script / start_drill
                                                    one capability on its own (each reserves "coach" quota)
    calendar_file                                   the plan's focus sessions as an .ics file
    capabilities                                    what the Coach can do, for a host's menu or help text
"""

from __future__ import annotations

from typing import Any

from ai_coach.models import Roadmap
from platform_core.host.context import get_snapshot
from platform_core.security.actor import ActorRef, user_id

CAPABILITIES = [
    {"id": "intake", "title": "Time and timeline", "summary": "Hours a week and target readiness; every plan uses "
                                                              "them."},
    {"id": "skill_gaps", "title": "Recruiter-ranked skill gaps", "summary": "What recruiters for the role weigh "
                                                                            "most, against open postings."},
    {"id": "roadmap", "title": "Multi-week plan", "summary": "Stages in week ranges (Wk 1-3 ...) with tasks "
                                                             "placed week by week."},
    {"id": "plan_update", "title": "Plan in motion", "summary": "Start week 1, make it lighter, add it to the "
                                                                "calendar, fallback tasks, readiness, pay."},
    {"id": "artifact", "title": "Proof templates", "summary": "Outlines and checklists for proof recruiters "
                                                              "accept."},
    {"id": "outreach", "title": "Ask scripts", "summary": "Referral, recommendation and shadowing messages, ready "
                                                          "to send."},
    {"id": "drill", "title": "Mock crits and drills", "summary": "Stakeholder pushback, leadership interviews, "
                                                                 "with scored feedback."},
    {"id": "interview_launch", "title": "Mock interview", "summary": "A full interview in the AI Interview "
                                                                     "module."},
    {"id": "resume_checker", "title": "Resume check", "summary": "ATS and recruiter checks against a role."},
    {"id": "resume_builder", "title": "Resume builder", "summary": "A truthful resume from the profile."},
    {"id": "interview_qna", "title": "Interview questions", "summary": "Practice questions with feedback."},
]


def capabilities(actor: ActorRef) -> list[dict[str, str]]:
    return [dict(c) for c in CAPABILITIES]


def active_roadmaps(actor: ActorRef, limit: int = 5) -> list[dict[str, Any]]:
    """The candidate's latest roadmaps with progress (e.g. for a profile or dashboard module)."""
    out = []
    for r in Roadmap.objects.filter(user_id=user_id(actor)).order_by("-created_at")[:limit]:
        steps = list(r.steps.all())
        out.append({"id": str(r.pk), "goal": r.goal, "weeks": r.weeks,
                    "done": sum(s.status == "done" for s in steps), "total": len(steps)})
    return out


def current_plan(actor: ActorRef) -> dict[str, Any] | None:
    """The latest plan in full (stages with week labels, tasks, buttons), or None."""
    from ai_coach.capabilities.plan import service as plan
    from ai_coach.capabilities.roadmap.service import roadmap_dict

    r = plan.latest(actor)
    return roadmap_dict(r) if r else None


def this_week(actor: ActorRef) -> dict[str, Any] | None:
    """This week of the latest plan: its tasks, focus sessions and the one thing to focus on. None without a
    plan."""
    from ai_coach.capabilities.plan import service as plan

    r = plan.latest(actor)
    if r is None or not r.tasks.exists():
        return None
    return plan.week(actor, r, plan.current_week(r))


def readiness(actor: ActorRef) -> dict[str, Any] | None:
    from ai_coach.capabilities.plan import service as plan

    r = plan.latest(actor)
    return plan.readiness_preview(actor, r, get_snapshot(actor)) if r else None


def benchmarks(actor: ActorRef, role: str) -> dict[str, Any]:
    from ai_coach.capabilities.plan import service as plan

    r = plan.latest(actor)
    return plan.benchmarks(actor, r if r and r.goal.lower() == role.lower() else None, role, get_snapshot(actor))


def skill_gaps(actor: ActorRef, role: str, focus: str = "") -> dict[str, Any]:
    from ai_coach.capabilities.skill_gaps import service
    from ai_coach.capabilities.skill_gaps.schemas import GapsArgs

    return service.analyse(actor, GapsArgs(role=role, focus=focus), get_snapshot(actor))


def artifact_outline(actor: ActorRef, kind: str, role: str = "", context: str = "") -> dict[str, Any]:
    from ai_coach.capabilities.artifacts import service
    from ai_coach.capabilities.artifacts.schemas import ArtifactArgs

    doc = service.outline(actor, ArtifactArgs(kind=kind[:40], role=role[:120], context=context[:600]),
                          get_snapshot(actor))
    if doc["kind"]:
        doc["markdown"] = service.markdown(doc)
    return doc


def outreach_script(actor: ActorRef, purpose: str, company: str = "", role: str = "",
                    recipient: str = "") -> dict[str, Any]:
    from ai_coach.capabilities.outreach import service
    from ai_coach.capabilities.outreach.schemas import OutreachArgs

    args = OutreachArgs.model_validate({"purpose": purpose, "company": company, "role": role,
                                        "recipient": recipient})
    return service.write(actor, args, get_snapshot(actor))


def start_drill(actor: ActorRef, kind: str, role: str = "") -> dict[str, Any]:
    from ai_coach.capabilities.drills import service
    from ai_coach.capabilities.drills.schemas import DrillArgs

    return service.drill_dict(service.start(actor, DrillArgs(kind=kind[:24], role=role[:120]), get_snapshot(actor)))


def calendar_file(actor: ActorRef) -> str | None:
    from ai_coach.capabilities.plan import service as plan

    r = plan.latest(actor)
    return plan.ics(actor, r) if r and r.tasks.exists() else None
