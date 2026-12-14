"""The candidate's profile and resume: their own KonnectNXT profile inside KonnectNXT, the stand-in Profile model
standalone.

KonnectNXT: the Coach reads the signed-in candidate's own profile through `knxt.profiles.public.own_profile_document`
(the owner's whole profile, private areas included - proposed in docs/ccr/own-profile-document.md). Until knxt has
it, the Coach runs without profile facts rather than borrow a system actor: `profile_documents` is for the search
index (system actors only, recruiter-visible areas only).
"""

from __future__ import annotations

import datetime as dt
import logging
from typing import Any

from platform_core import on_knxt
from platform_core.host import resume_parse
from platform_core.host.types import CareerSnapshot, ProfileItem, SkillRef
from platform_core.security.actor import ActorRef

log = logging.getLogger("platform.host")

KNXT_LEVELS = {"Working knowledge": "beginner", "Proficient": "intermediate", "Advanced": "advanced"}
LIMITS = {"experience": 8, "projects": 6, "certifications": 8}
SUMMARY_CHARS = 300


def get_snapshot(actor: ActorRef) -> CareerSnapshot:
    if on_knxt():
        doc = _knxt_document(actor)
        return _from_document(doc) if doc is not None else CareerSnapshot()
    p = _standalone_profile(actor)
    if p is None:
        return CareerSnapshot()
    parsed = resume_parse.parse(p.resume_text) if p.resume_text else {}
    # what they entered (or checked after an upload) wins; the resume fills what they left empty
    entered = {"experience": p.experience, "projects": p.projects}
    return CareerSnapshot(
        career_stage=p.career_stage, headline=p.headline, current_role=p.current_role,
        current_company=p.current_company, target_role=p.target_role,
        years_experience=0 if p.career_stage == "fresher" else p.years_experience,
        education=p.education, graduation_year=p.graduation_year, location=p.location,
        skills=[SkillRef(name=s.get("name", ""), level=s.get("level") or "", evidence=s.get("evidence") or "")
                for s in p.skills if s.get("name")],
        about=parsed.get("about", ""),
        **{k: [_entry(i) for i in (entered.get(k) or parsed.get(k, []))[: LIMITS[k]]] for k in LIMITS},
        has_resume=bool(p.resume_text.strip()))


def _entry(raw: dict[str, Any]) -> ProfileItem:
    return ProfileItem(title=_text(raw.get("title"), 120), org=_text(raw.get("org"), 120),
                       start=_text(raw.get("start"), 20), end=_text(raw.get("end"), 20),
                       current=bool(raw.get("current")), summary=_text(raw.get("summary")))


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
    """The candidate's own ProfileDocument, or None (no profile yet, or a knxt without own_profile_document)."""
    from knxt.profiles import public as profiles

    read = getattr(profiles, "own_profile_document", None)
    if read is None:
        log.warning("knxt.profiles.public.own_profile_document is missing: the Coach runs without profile facts")
        return None
    return read(actor)


def _year(value: Any) -> int | None:
    text = str(value or "")[:4]
    return int(text) if text.isdigit() else None


def _text(value: Any, limit: int = SUMMARY_CHARS) -> str:
    return " ".join(str(value or "").split())[:limit]


def _items(doc: Any, key: str, org: str = "org", start: str = "start", end: str = "end") -> list[ProfileItem]:
    out = []
    for item in list(doc.sections.get(key, []))[: LIMITS[key]]:
        out.append(ProfileItem(
            title=_text(getattr(item, "title", ""), 120), org=_text(getattr(item, org, ""), 120),
            start=_text(getattr(item, start, ""), 20), end=_text(getattr(item, end, ""), 20),
            current=bool(getattr(item, "current", False)), summary=_text(getattr(item, "description", ""))))
    return out


def _from_document(doc: Any) -> CareerSnapshot:
    experience = list(doc.sections.get("experience", []))
    education = list(doc.sections.get("education", []))
    skills = list(doc.sections.get("skills", []))
    current = next((e for e in experience if e.current), experience[0] if experience else None)
    this_year = dt.date.today().year
    years = sum(max(0, (_year(e.end) or this_year) - (_year(e.start) or this_year)) for e in experience)
    first_school = education[0] if education else None
    return CareerSnapshot(
        career_stage="experienced" if experience else ("fresher" if education else ""),
        headline=doc.intro.headline or "", location=doc.intro.location or "",
        current_role=current.title if current else "", current_company=doc.intro.company or "",
        years_experience=float(years),
        education=f"{first_school.title}, {first_school.org}" if first_school else "",
        skills=[SkillRef(name=s.title, level=KNXT_LEVELS.get(s.level or "", ""), evidence="profile skill")
                for s in skills],
        about=_text(doc.about, 600),
        experience=_items(doc, "experience"), projects=_items(doc, "projects"),
        certifications=_items(doc, "certifications", start="issued", end="expires"),
        has_resume=bool(experience or doc.about))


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
