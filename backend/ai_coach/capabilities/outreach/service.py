"""Outreach and ask scripts: one bounded model call, then the application's checks - each channel's length limit,
and no invented facts (numbers or years the candidate's own material doesn't support become placeholders).

A referral ask is tied to a real target: the company's open job for the role (host.jobs) and, inside KonnectNXT,
how many members there can refer (host.network) - labelled like "Referral · PhonePe". A negotiation script gets the
pay band (host.market)."""

from __future__ import annotations

import json
from typing import Any, get_args

from ai_coach import prompts
from ai_coach.capabilities.outreach.schemas import Channel, OutreachArgs, OutreachOut, Purpose
from ai_coach.capabilities.resume_builder.validators import enforce
from ai_coach.domain.entities import CapabilityResult, Card
from platform_core.host import billing, jobs, market, network
from platform_core.llm import gateway as ai
from platform_core.security.actor import ActorRef

LIMITS = {"linkedin": 600, "email": 1100, "whatsapp": 400}
LABELS = {"referral": "Referral", "recommendation": "Recommendation", "shadowing": "Shadowing",
          "informational": "Intro chat", "mentorship": "Mentorship", "crit_request": "Crit request",
          "negotiation": "Negotiation"}


def _trim(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(". ", 1)[0]
    return (cut if len(cut) > limit // 2 else text[: limit - 3].rsplit(" ", 1)[0]) + "."


def facts(actor: ActorRef, args: OutreachArgs, profile: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if args.company or args.role:
        job = next((j for j in jobs.search(actor, f"{args.role} {args.company}", limit=20)
                    if not args.company or args.company.lower() in j.company.lower()), None)
        if job:
            out["job"] = {"id": job.id, "title": job.title, "company": job.company, "location": job.location}
    if args.purpose == "referral" and args.company:
        out["referrers"] = network.referrers(actor, args.company).model_dump()
    if args.purpose == "negotiation" and args.role:
        band = market.benchmark(actor, args.role, profile.get("location") or None,
                                int(profile.get("years_experience") or 0) or None)
        if not band.estimate_only and band.p50:
            out["pay_band"] = {"p25": band.p25, "p50": band.p50, "p75": band.p75, "source": band.source}
    return out


def label(args: OutreachArgs, known: dict[str, Any]) -> str:
    target = args.company or (known.get("job") or {}).get("company", "")
    role = (known.get("job") or {}).get("title") or args.role
    short = "".join(w[0] for w in role.split()[1:]) if args.purpose == "referral" and args.company and role else ""
    who = f"{target} {role.split()[0]} {short}".strip() if short else target or role
    return f"{LABELS[args.purpose]} · {who}" if who else LABELS[args.purpose]


def write(actor: ActorRef, args: OutreachArgs, profile: dict[str, Any]) -> dict[str, Any]:
    known = facts(actor, args, profile)
    with billing.reserve(actor, "coach"):
        out = ai.generate(actor, prompts.OUTREACH, {**args.model_dump(), "facts": known, "profile": profile},
                          OutreachOut)
    source = json.dumps({"profile": profile, "context": args.context, "facts": known}, default=str)
    messages, unverified = [], []
    for m in out.messages:
        body, problems = enforce(_trim(m.body, LIMITS[m.channel]), source)
        unverified += [p for p in problems if not p.startswith("skill ")]
        messages.append({"channel": m.channel, "subject": m.subject if m.channel == "email" else "", "body": body,
                         "chars": len(body), "limit": LIMITS[m.channel]})
    follow_up, problems = enforce(_trim(out.follow_up, 600), source)
    unverified += [p for p in problems if not p.startswith("skill ")]
    return {"purpose": args.purpose, "label": label(args, known), "company": args.company, "role": args.role,
            "facts": known, "messages": messages, "follow_up": follow_up, "tips": out.tips,
            "unverified": sorted(set(unverified))}


def run(actor: ActorRef, args: dict[str, Any], context: dict[str, Any]) -> CapabilityResult:
    profile = context.get("profile", {})
    clean: dict[str, Any] = {k: str(args.get(k) or "")[:n] for k, n in (("company", 120), ("role", 120),
                                                                      ("recipient", 120), ("context", 600))}
    if args.get("purpose") in get_args(Purpose):
        clean["purpose"] = args["purpose"]
    channels = [c for c in args.get("channels") or [] if c in get_args(Channel)][:3]
    if channels:
        clean["channels"] = channels
    a = OutreachArgs.model_validate(clean)
    if not a.role:
        a = a.model_copy(update={"role": profile.get("target_role") or ""})
    data = write(actor, a, profile)
    refs = (data["facts"].get("referrers") or {}).get("count", 0)
    extra = f" {refs} member{'s' if refs != 1 else ''} at {a.company} can refer you." if refs else ""
    return CapabilityResult(capability="outreach", text=f"Here's your **{data['label']}** message, ready to send - "
                            f"swap in the [placeholders] first.{extra}", cards=[Card(type="outreach", data=data)])
