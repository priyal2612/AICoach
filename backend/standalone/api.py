"""Stand-in endpoints for what KonnectNXT's other apps serve: the candidate's profile and resume upload (profiles),
the job list (jobs) and the plan allowance (billing). Mounted at /api/v1/host/; they are not moved into KonnectNXT."""

from __future__ import annotations

import json
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from platform_core.host import billing, skills
from platform_core.host.resume_file import ResumeFileError, extract_text
from platform_core.security.actor import actor_from_request
from platform_core.storage import resumes
from standalone.core.errors import ValidationFailed
from standalone.models import Job, Profile


class SkillIn(BaseModel):
    name: str
    level: Literal["beginner", "intermediate", "advanced", ""] = "beginner"
    evidence: str = ""


class ProfileIn(BaseModel):
    headline: str = ""
    current_role: str = ""
    target_role: str = ""
    years_experience: float = Field(default=0, ge=0, le=60)
    education: str = ""
    location: str = ""
    skills: list[SkillIn] = []
    resume_text: str = Field(default="", max_length=60000)


def profile_dict(p: Profile) -> dict[str, Any]:
    return {"headline": p.headline, "current_role": p.current_role, "target_role": p.target_role,
            "years_experience": p.years_experience, "education": p.education, "location": p.location,
            "skills": p.skills, "resume_text": p.resume_text, "plan": p.plan}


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
        for key, value in body.model_dump().items():
            setattr(p, key, value)
        p.save()
        return Response(profile_dict(p))


class ProfileResumeView(APIView):
    """Upload a resume file (multipart field "file"): its text is saved to the profile, with the skills it names, and
    the original file is kept in GCS as profile_<target role>_resume_<date>_<ref>.<ext>."""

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
        resumes.keep(request.user.pk, f.name or "", data, company="profile", role=p.target_role or p.current_role)
        p.resume_text = text
        known = {s["name"].lower() for s in p.skills}
        found = skills.find_skills(text)
        p.skills += [{"name": n, "level": "", "evidence": "listed in uploaded resume"} for n in found if n not in known]
        p.save()
        return Response({"words": len(text.split()), "skills_found": found, "preview": text[:400]})


class JobsView(APIView):
    def get(self, request: Request) -> Response:
        return Response([{"id": str(j.pk), "title": j.title, "company": j.company, "location": j.location}
                         for j in Job.objects.order_by("-created_at")[:50]])


class QuotaView(APIView):
    def get(self, request: Request) -> Response:
        return Response(billing.remaining(actor_from_request(request)))
