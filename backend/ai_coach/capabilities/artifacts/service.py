"""Artifact templates and outlines: a reviewed structure from templates.py, tailored by one bounded model call. The
application keeps the template's sections (headings the model changed or dropped are restored from the template)
and falls back to the plain template when the model is unavailable."""

from __future__ import annotations

from typing import Any

from ai_coach import prompts
from ai_coach.capabilities.artifacts import templates
from ai_coach.capabilities.artifacts.schemas import ArtifactArgs, ArtifactOut
from ai_coach.domain.entities import CapabilityResult, Card
from platform_core.host import billing
from platform_core.llm import gateway as ai
from platform_core.security.actor import ActorRef


def outline(actor: ActorRef, args: ArtifactArgs, profile: dict[str, Any]) -> dict[str, Any]:
    kind = args.kind if args.kind in templates.TEMPLATES else templates.match(f"{args.kind} {args.context}")
    if not kind:
        return {"kind": "", "choices": templates.kinds()}
    base = templates.base(kind)
    role = args.role or profile.get("target_role") or ""
    try:
        with billing.reserve(actor, "coach"):
            out = ai.generate(actor, prompts.ARTIFACT, {"template": base, "role": role, "context": args.context,
                                                         "profile": profile}, ArtifactOut)
    except ai.AIError:
        return {**base, "role": role, "tailored": False}
    tailored = {s.heading.strip().lower(): s for s in out.sections}
    sections = []
    for s in base["sections"]:
        t = tailored.get(s["heading"].lower())
        sections.append({"heading": s["heading"], "prompt": t.prompt if t else s["prompt"],
                         "example": t.example if t else ""})
    return {**base, "role": role, "sections": sections, "tailored": True,
            "checklist": base["checklist"] + [c for c in out.extra_checklist if c not in base["checklist"]][:3]}


def markdown(doc: dict[str, Any]) -> str:
    """The outline as a document to copy into a doc editor."""
    lines = [f"# {doc['title']}", "", f"_{doc['purpose']}_", ""]
    for s in doc["sections"]:
        lines += [f"## {s['heading']}", "", s["prompt"], ""]
        if s.get("example"):
            lines += [f"> e.g. {s['example']}", ""]
    lines += ["## Checklist", "", *[f"- [ ] {c}" for c in doc["checklist"]]]
    return "\n".join(lines)


def run(actor: ActorRef, args: dict[str, Any], context: dict[str, Any]) -> CapabilityResult:
    # the router may describe the kind in words ("a leadership positioning brief"): match it, don't reject it
    said = " ".join(str(args.get(k) or "") for k in ("kind", "context"))
    kind = str(args.get("kind") or "")
    a = ArtifactArgs(kind=kind if kind in templates.TEMPLATES else templates.match(said),
                     role=str(args.get("role") or "")[:120], context=str(args.get("context") or "")[:600])
    doc = outline(actor, a, context.get("profile", {}))
    if not doc["kind"]:
        names = ", ".join(c["title"] for c in doc["choices"])
        return CapabilityResult(capability="artifact", status="needs_info",
                                text=f"Which one should I outline? I have: {names}.",
                                cards=[Card(type="artifact_choices", data=doc)])
    doc["markdown"] = markdown(doc)
    return CapabilityResult(capability="artifact", text=f"Here's an outline for your **{doc['title']}**. "
                            f"{doc['purpose']} Fill each section, then tick the checklist.",
                            cards=[Card(type="artifact", data=doc)], data={"kind": doc["kind"]})
