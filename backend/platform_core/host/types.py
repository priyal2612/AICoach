"""What the coach reads from its host, in the coach's own shape. The adapters in this package fill these from the
standalone stand-ins or from KonnectNXT's DTOs (ProfileDocument, JobCard)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


class SkillRef(_Frozen):
    name: str
    level: str = ""  # beginner | intermediate | advanced | "" (unknown)
    evidence: str = ""


class ProfileItem(_Frozen):
    """One role, project or certification from the profile (or the resume, standalone)."""

    title: str
    org: str = ""
    start: str = ""  # as written: "2023", "Jan 2023", "2023-01"
    end: str = ""
    current: bool = False
    summary: str = ""  # what they did, at most ~300 characters


class CareerSnapshot(_Frozen):
    """The candidate facts every coach prompt gets: who they are professionally and what they have done, so answers
    are about this candidate. Never the name, email, phone or pay."""

    career_stage: str = ""  # fresher | experienced | "" (not said)
    headline: str = ""
    current_role: str = ""
    current_company: str = ""
    target_role: str = ""
    years_experience: float = 0
    education: str = ""
    graduation_year: int | None = None
    location: str = ""
    skills: list[SkillRef] = []
    about: str = ""  # the profile's summary, at most ~600 characters
    experience: list[ProfileItem] = []  # most recent first
    projects: list[ProfileItem] = []
    certifications: list[ProfileItem] = []
    has_resume: bool = False  # the full text is there for the capabilities that need it (get_resume)


class JobRef(_Frozen):
    id: str  # a UUID as text: the model passes it back in tool calls
    title: str
    company: str = ""  # empty for KonnectNXT jobs (JobCard never names a confidential client)
    location: str = ""
    description: str = ""  # the text a fit check parses
