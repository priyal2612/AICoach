"""Stand-in endpoints for what KonnectNXT's other apps serve: the candidate's profile and resume upload (profiles),
the job list (jobs) and the plan allowance (billing). Mounted at /api/v1/host/; they are not moved into KonnectNXT."""

from __future__ import annotations

import json
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from platform_core.host import billing, resume_parse, skills
from platform_core.host.resume_file import ResumeFileError, extract_text
from platform_core.security.actor import actor_from_request
from platform_core.storage import resumes
from standalone.core.errors import ValidationFailed
from standalone.models import Job, Profile


class SkillIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    level: Literal["beginner", "intermediate", "advanced", ""] = ""
    evidence: str = Field(default="", max_length=200)


class EntryIn(BaseModel):
    """A role, internship or project."""

    title: str = Field(min_length=1, max_length=120)
    org: str = Field(default="", max_length=120)
    start: str = Field(default="", max_length=20)
    end: str = Field(default="", max_length=20)
    current: bool = False
    summary: str = Field(default="", max_length=600)


class ProfileIn(BaseModel):
    """PUT sends only what changed: a field left out keeps its value (the resume text is never wiped by a form)."""

    career_stage: Literal["fresher", "experienced", ""] = ""
    headline: str = Field(default="", max_length=200)
    current_role: str = Field(default="", max_length=120)
    current_company: str = Field(default="", max_length=120)
    target_role: str = Field(default="", max_length=120)
    years_experience: float = Field(default=0, ge=0, le=60)
    education: str = Field(default="", max_length=200)
    graduation_year: int | None = Field(default=None, ge=1950, le=2040)
    location: str = Field(default="", max_length=120)
    skills: list[SkillIn] = Field(default=[], max_length=60)
    experience: list[EntryIn] = Field(default=[], max_length=15)
    projects: list[EntryIn] = Field(default=[], max_length=12)
    resume_text: str = Field(default="", max_length=60000)


def profile_dict(p: Profile) -> dict[str, Any]:
    return {"career_stage": p.career_stage, "headline": p.headline, "current_role": p.current_role,
            "current_company": p.current_company, "target_role": p.target_role,
            "years_experience": p.years_experience, "education": p.education,
            "graduation_year": p.graduation_year, "location": p.location, "skills": p.skills,
            "experience": p.experience, "projects": p.projects,
            "has_resume": bool(p.resume_text.strip()), "resume_name": p.resume_name,
            "resume_words": len(p.resume_text.split()), "plan": p.plan, "complete": complete(p)}


def complete(p: Profile) -> bool:
    """Enough for the Coach to answer for this person: their stage, and a resume or what they've done."""
    did = bool(p.resume_text.strip() or p.experience or p.projects)
    known = bool(p.career_stage or p.current_role or p.education)
    return did and known


class ProfileView(APIView):
    def get(self, request: Request) -> Response:
        p, _ = Profile.objects.get_or_create(user=request.user)
        return Response(profile_dict(p))

    def put(self, request: Request) -> Response:
        try:
            body = ProfileIn.model_validate(request.data)
        except ValidationError as e:
            raise ValidationFailed("One or more fields are invalid.",
                                   errors=json.loads(e.json(include_url=False, include_input=False))) from None
        p, _ = Profile.objects.get_or_create(user=request.user)
        for key, value in body.model_dump(exclude_unset=True).items():
            setattr(p, key, value)
        if p.career_stage == "fresher" and "years_experience" not in body.model_fields_set:
            p.years_experience = 0
        p.save()
        return Response(profile_dict(p))


class ProfileResumeView(APIView):
    """POST a resume file (multipart field "file"): its text is saved to the profile with the skills it names, and
    the original file is kept in GCS as profile_<target role>_resume_<date>_<ref>.<ext>. Fields still empty are
    filled from it (roles, projects, the stage) for the candidate to check; nothing they entered is replaced.
    DELETE removes the resume text (what they entered stays)."""

    def post(self, request: Request) -> Response:
        f = request.FILES.get("file")
        if not f:
            raise ValidationFailed("Send the resume as multipart field 'file'.")
        data = f.read()
        try:
            text = extract_text(f.name or "", data)
        except ResumeFileError as e:
            raise ValidationFailed(str(e)) from None
        p, _ = Profile.objects.get_or_create(user=request.user)
        resumes.keep(str(request.user.pk), f.name or "", data, company="profile", role=p.target_role or p.current_role)
        p.resume_text, p.resume_name = text, (f.name or "")[:200]
        known = {s["name"].lower() for s in p.skills}
        found = skills.find_skills(text)
        p.skills += [{"name": n, "level": "", "evidence": "listed in uploaded resume"} for n in found if n not in known]
        parsed = resume_parse.parse(text)
        filled = []
        for key in ("experience", "projects"):
            if not getattr(p, key) and parsed[key]:
                setattr(p, key, parsed[key])
                filled.append(key)
        if not p.career_stage:
            p.career_stage = "experienced" if parsed["experience"] else "fresher"
            filled.append("career_stage")
        if not p.current_role and parsed["experience"]:
            latest = parsed["experience"][0]
            p.current_role, p.current_company = latest["title"], p.current_company or latest["org"]
            filled.append("current_role")
        p.save()
        return Response({"words": len(text.split()), "skills_found": found, "preview": text[:400], "filled": filled,
                         "profile": profile_dict(p)})

    def delete(self, request: Request) -> Response:
        p, _ = Profile.objects.get_or_create(user=request.user)
        p.resume_text, p.resume_name = "", ""
        p.save(update_fields=["resume_text", "resume_name", "updated_at"])
        return Response(profile_dict(p))


class JobsView(APIView):
    def get(self, request: Request) -> Response:
        return Response([{"id": str(j.pk), "title": j.title, "company": j.company, "location": j.location}
                         for j in Job.objects.order_by("-created_at")[:50]])


class QuotaView(APIView):
    def get(self, request: Request) -> Response:
        return Response(billing.remaining(actor_from_request(request)))
