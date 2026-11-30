"""The candidate's profile and resume: knxt.profiles.public (own_profile_id, profile_documents) inside KonnectNXT,
the stand-in Profile model standalone."""

from __future__ import annotations

import datetime as dt
from typing import Any

from platform_core import on_knxt
from platform_core.host.types import CareerSnapshot, SkillRef
from platform_core.security.actor import ActorRef

KNXT_LEVELS = {"Working knowledge": "beginner", "Proficient": "intermediate", "Advanced": "advanced"}


def get_snapshot(actor: ActorRef) -> CareerSnapshot:
    if on_knxt():
        doc = _knxt_document(actor)
        return _from_document(doc) if doc is not None else CareerSnapshot()
    p = _standalone_profile(actor)
    if p is None:
        return CareerSnapshot()
    return CareerSnapshot(
        headline=p.headline, current_role=p.current_role, target_role=p.target_role,
        years_experience=p.years_experience, education=p.education, location=p.location,
        skills=[SkillRef(name=s.get("name", ""), level=s.get("level") or "", evidence=s.get("evidence") or "")
                for s in p.skills if s.get("name")])


def get_resume_text(actor: ActorRef) -> str:
    """The candidate's resume as plain text ("" when there is none). In KonnectNXT, the profile rendered as text."""
    if on_knxt():
        doc = _knxt_document(actor)
        return _document_text(doc) if doc is not None else ""
    p = _standalone_profile(actor)
    return p.resume_text if p else ""


# ---- standalone
def _standalone_profile(actor: ActorRef) -> Any:
    from standalone.models import Profile

    return Profile.objects.filter(user_id=actor.id).first() if actor.is_user and actor.id else None


# ---- KonnectNXT
def _knxt_document(actor: ActorRef) -> Any:
    from knxt.profiles import public as profiles

    profile_id = profiles.own_profile_id(actor)
    if profile_id is None:
        return None
    return profiles.profile_documents(actor, [profile_id]).get(profile_id)


def _year(value: Any) -> int | None:
    text = str(value or "")[:4]
    return int(text) if text.isdigit() else None


def _from_document(doc: Any) -> CareerSnapshot:
    experience = list(doc.sections.get("experience", []))
    education = list(doc.sections.get("education", []))
    skills = list(doc.sections.get("skills", []))
    current = next((e for e in experience if e.current), experience[0] if experience else None)
    this_year = dt.date.today().year
    years = sum(max(0, (_year(e.end) or this_year) - (_year(e.start) or this_year)) for e in experience)
    first_school = education[0] if education else None
    return CareerSnapshot(
        headline=doc.intro.headline or "", location=doc.intro.location or "",
        current_role=current.title if current else "", years_experience=float(years),
        education=f"{first_school.title}, {first_school.org}" if first_school else "",
        skills=[SkillRef(name=s.title, level=KNXT_LEVELS.get(s.level or "", ""), evidence="profile skill")
                for s in skills])


def _document_text(doc: Any) -> str:
    lines = [doc.intro.headline or "", "Summary", doc.about or ""]
    for key, heading in (("experience", "Experience"), ("projects", "Projects"), ("education", "Education"),
                         ("certifications", "Certifications"), ("skills", "Skills")):
        items = doc.sections.get(key, [])
        if items:
            lines.append(heading)
        for item in items:
            data = item.model_dump(mode="json", exclude_none=True)
            lines.append(" - ".join(str(v) for k, v in data.items() if k in (
                "title", "org", "start", "end", "description", "field", "issued")))
    return "\n".join(line for line in lines if line)
