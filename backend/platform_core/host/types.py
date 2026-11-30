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


class CareerSnapshot(_Frozen):
    """The candidate facts every coach prompt gets. Never the name, email, phone or pay."""

    headline: str = ""
    current_role: str = ""
    target_role: str = ""
    years_experience: float = 0
    education: str = ""
    location: str = ""
    skills: list[SkillRef] = []


class JobRef(_Frozen):
    id: str  # a UUID as text: the model passes it back in tool calls
    title: str
    company: str = ""  # empty for KonnectNXT jobs (JobCard never names a confidential client)
    location: str = ""
    description: str = ""  # the text a fit check parses
