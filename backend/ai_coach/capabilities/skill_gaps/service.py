"""Recruiter-prioritized skill gaps: the model names the gaps and how much recruiters weigh each; the ranking is
computed here so it is stable and explainable:

    priority = 50% recruiter importance + 35% demand in open postings for the role + 15% size of the gap

Strong areas drop out. The ranked list feeds the plan (stages target the top gaps) and readiness (as weights).
"""

from __future__ import annotations

from typing import Any

from ai_coach import prompts
from ai_coach.capabilities.plan.readiness import key
from ai_coach.capabilities.skill_gaps.schemas import GapsArgs, GapsOut
from ai_coach.domain.entities import CapabilityResult, Card
from platform_core.host import billing, market
from platform_core.llm import gateway as ai
from platform_core.security.actor import ActorRef

GAP_SIZE = {"none": 1.0, "some": 0.5, "strong": 0.0}


def rank(out: GapsOut, demand: market.Demand) -> list[dict[str, Any]]:
    share = {key(s.name): s for s in demand.skills}
    ranked = []
    for g in out.gaps:
        if g.current_level == "strong":
            continue
        d = share.get(key(g.name))
        demand_share = d.share if d else 0.0
        score = 0.5 * g.recruiter_importance / 5 + 0.35 * demand_share + 0.15 * GAP_SIZE[g.current_level]
        ranked.append({**g.model_dump(), "priority": round(100 * score), "weight": round(score, 3),
                       "demand": {"share": demand_share, "postings": d.postings if d else 0,
                                  "of": demand.postings}})
    ranked.sort(key=lambda g: (-g["priority"], g["name"]))
    for i, item in enumerate(ranked, start=1):
        item["rank"] = i
        item["band"] = "top" if item["priority"] >= 70 else "high" if item["priority"] >= 50 else "worth it"
    return ranked


MIN_POSTINGS = 3  # fewer open postings than this are too few to show as demand


def analyse(actor: ActorRef, args: GapsArgs, profile: dict[str, Any]) -> dict[str, Any]:
    with billing.reserve(actor, "coach"):
        out = ai.generate(actor, prompts.SKILL_GAPS, {**args.model_dump(), "profile": profile}, GapsOut)
    demand = market.demand(actor, args.role, extra_terms=[g.name for g in out.gaps])
    return {"role": args.role, "postings": demand.postings, "gaps": rank(out, demand)}


def run(actor: ActorRef, args: dict[str, Any], context: dict[str, Any]) -> CapabilityResult:
    profile = context.get("profile", {})
    role = str(args.get("role") or profile.get("target_role") or "").strip()
    if not role:
        return CapabilityResult(capability="skill_gaps", status="needs_info",
                                text="Which role should I compare you against?")
    result = analyse(actor, GapsArgs.model_validate({**args, "role": role}), profile)
    gaps = result["gaps"]
    top = ", ".join(g["name"] for g in gaps[:3])
    # one or two postings say nothing about demand ("in 0 of 1 postings"): mention them from MIN_POSTINGS on
    seen = f" (weighed against {result['postings']} open postings)" if result["postings"] >= MIN_POSTINGS else ""
    text = (f"Here are your gaps for **{role}**, ranked the way recruiters would weigh them{seen}. Start with: {top}."
            if gaps else f"Your profile already covers what recruiters look for in a {role}.")
    return CapabilityResult(capability="skill_gaps", text=text, cards=[Card(type="skill_gaps", data=result)],
                            data={"role": role, "gaps": [{"name": g["name"], "weight": g["weight"],
                                                          "priority": g["priority"], "category": g["category"]}
                                                         for g in gaps[:8]]})
