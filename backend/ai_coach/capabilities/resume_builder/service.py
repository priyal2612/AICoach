"""Resume builder: build a resume from the candidate's own facts, or improve their existing one. One bounded model
call, then validators.enforce() removes any number or year the candidate never gave and reports unsupported
skills - the model can't add experience, qualifications or achievements."""

from __future__ import annotations

import re
from typing import Any

from ai_coach import prompts
from ai_coach.capabilities.resume_builder import validators
from ai_coach.capabilities.resume_builder.schemas import BuildArgs, ResumeDraftOut
from ai_coach.domain.entities import CapabilityResult, Card
from ai_coach.models import ResumeDraft
from platform_core.errors import ValidationFailed
from platform_core.host import billing
from platform_core.host.profiles import get_resume_text
from platform_core.llm import gateway as ai
from platform_core.security.actor import ActorRef, user_id


def _clean(markdown: str) -> str:
    return re.sub(r"^```(?:markdown)?\s*|```\s*$", "", markdown.strip())


def draft(actor: ActorRef, args: BuildArgs, profile: dict[str, Any], issues: list[str] | None = None) -> ResumeDraft:
    if args.mode == "build":
        if args.facts is None or not (args.facts.experience or args.facts.projects or args.facts.education):
            raise ValidationFailed("Add your experience, projects or education first; I only use facts you give me.")
        source = "\n".join(str(v) for v in args.facts.model_dump().values()) + "\n" + str(profile)
        task, payload = prompts.RESUME_BUILD, {"facts": args.facts.model_dump(), "profile": profile,
                                               "target_role": args.target_role,
                                               "job_description": args.job_description, "style": args.style}
    else:
        source = args.resume_text or get_resume_text(actor)
        if len(source.split()) < 30:
            raise ValidationFailed("I need your resume first: upload it to your profile or paste it.")
        task, payload = prompts.RESUME_IMPROVE, {"resume_text": source, "instructions": args.instructions,
                                                 "target_role": args.target_role,
                                                 "job_description": args.job_description, "issues": issues or []}
    with billing.reserve(actor, "resume_build"):
        out = ai.generate(actor, task, payload, ResumeDraftOut)
    markdown, unverified = validators.enforce(_clean(out.markdown), source)
    return ResumeDraft.objects.create(user_id=user_id(actor), kind=args.mode, target_role=args.target_role,
                                      markdown=markdown, unverified=unverified)


def draft_dict(d: ResumeDraft) -> dict[str, Any]:
    return {"id": str(d.pk), "kind": d.kind, "target_role": d.target_role, "markdown": d.markdown,
            "unverified": d.unverified, "created_at": d.created_at}


def run(actor: ActorRef, args: dict[str, Any], context: dict[str, Any]) -> CapabilityResult:
    profile = context.get("profile", {})
    prior = context.get("prior", {}).get("resume_checker", {})
    a = BuildArgs.model_validate({**args, "target_role": args.get("target_role") or profile.get("target_role", "")})
    d = draft(actor, a, profile, issues=prior.get("top_issues"))
    text = f"I've {'built' if a.mode == 'build' else 'improved'} your resume" + \
        (f" for {a.target_role}" if a.target_role else "") + ". Check the [placeholders] before you use it."
    if d.unverified:
        text += " I removed details you didn't give me; add them only if they are true."
    return CapabilityResult(capability="resume_builder", text=text,
                            cards=[Card(type="resume_draft", data=draft_dict(d))], data={"draft_id": str(d.pk)})
