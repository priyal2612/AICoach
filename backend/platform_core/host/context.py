"""The candidate context every AI task starts from (LLD 6.1): a small, task-specific packet. The model never sees raw
rows.

The profile comes from platform_core.host.profiles (name, email, phone and pay are never in it). The gateway redacts
emails and phone numbers in every input; skills.redact() also removes pay (CTC) lines, which it does not.

Both apps use this; each capability takes only the parts it needs (data minimisation).
"""

from __future__ import annotations

from typing import Any

from platform_core.host import profiles, skills
from platform_core.security.actor import ActorRef

RESUME_CHARS = 12000


def get_snapshot(actor: ActorRef) -> dict[str, Any]:
    snap = profiles.get_snapshot(actor).model_dump()
    snap["headline"] = skills.redact(snap["headline"])
    return snap


def get_resume(actor: ActorRef) -> str:
    return skills.redact(profiles.get_resume_text(actor))[:RESUME_CHARS]


def build(actor: ActorRef, query: str = "", with_resume: bool = False) -> dict[str, Any]:
    ctx: dict[str, Any] = {
        "snapshot": get_snapshot(actor),
        "skill_matches": [skills.skill_info(s) for s in skills.find_skills(query)][:5],
    }
    if with_resume:
        resume = get_resume(actor)
        if resume:
            ctx["resume"] = resume
    return ctx
