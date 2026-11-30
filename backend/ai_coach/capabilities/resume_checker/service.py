"""Resume checker: deterministic checks, one bounded model review, then validation - suggestions that would add
claims the resume does not support are flagged, and the score is anchored by the rule-based checks."""

from __future__ import annotations

import hashlib
from typing import Any

from ai_coach import prompts
from ai_coach.capabilities.resume_builder.validators import unsupported_claims
from ai_coach.capabilities.resume_checker import validators
from ai_coach.capabilities.resume_checker.schemas import CheckArgs, CheckOut
from ai_coach.domain.entities import CapabilityResult, Card
from ai_coach.models import ResumeCheck
from platform_core.errors import ValidationFailed
from platform_core.host import billing, jobs, skills
from platform_core.host.profiles import get_resume_text
from platform_core.llm import gateway as ai
from platform_core.security.actor import ActorRef, user_id


def check(actor: ActorRef, args: CheckArgs, profile: dict[str, Any]) -> ResumeCheck:
    resume = args.resume_text or get_resume_text(actor)
    if len(resume.split()) < 30:
        raise ValidationFailed("I need your resume first: upload it to your profile or paste it.")
    jd = args.job_description
    target = args.target or profile.get("target_role", "")
    if args.job_id and not jd:
        job = jobs.get(actor, args.job_id)
        jd, target = (job.description, job.title) if job else ("", target)
    c = validators.checks(resume, jd)
    with billing.reserve(actor, "resume_check"):
        out = ai.generate(actor, prompts.RESUME_CHECK, {"resume": skills.redact(resume), "checks": c,
                                                        "target": target, "job_description": jd}, CheckOut)
    suggestions = []
    for s in sorted(out.suggestions, key=lambda s: s.priority):
        d = s.model_dump()
        added = unsupported_claims(s.after, resume)
        if added:  # a rewrite may not add what the resume doesn't say
            d["flag"], d["unsupported"] = "adds_unsupported_claims", added
        suggestions.append(d)
    previous = ResumeCheck.objects.filter(user_id=user_id(actor), target=target[:200]).order_by("-created_at").first()
    return ResumeCheck.objects.create(
        user_id=user_id(actor), resume_hash=hashlib.sha256(resume.encode()).hexdigest()[:16], target=target[:200],
        job_description=jd, score=validators.blended_score(out.score, c), checks=c,
        sections=[s.model_dump() for s in out.sections], suggestions=suggestions,
        previous_score=previous.score if previous else None)


def check_dict(r: ResumeCheck) -> dict[str, Any]:
    return {"id": str(r.pk), "score": r.score, "previous_score": r.previous_score, "target": r.target,
            "checks": r.checks, "sections": r.sections, "suggestions": r.suggestions, "created_at": r.created_at}


def run(actor: ActorRef, args: dict[str, Any], context: dict[str, Any]) -> CapabilityResult:
    r = check(actor, CheckArgs.model_validate(args), context.get("profile", {}))
    top = [s["issue"] for s in r.suggestions[:3]]
    text = f"Your resume scores **{r.score:.0f}/100** (an estimate)" + (f" for {r.target}" if r.target else "") + "."
    if r.previous_score is not None:
        text += f" Last time it was {r.previous_score:.0f}."
    if top:
        text += " Top fixes: " + "; ".join(top) + "."
    return CapabilityResult(capability="resume_checker", text=text, cards=[Card(type="resume_check",
                                                                                 data=check_dict(r))],
                            data={"check_id": str(r.pk), "score": r.score, "top_issues": top})
