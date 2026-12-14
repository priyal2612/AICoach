"""Mock crits and leadership drills: a scenario, then up to MAX_TURNS answers, each with structured feedback.
The model sets the scene and judges each answer against the drill's fixed rubric; the application checks its work:
quotes must be the candidate's real words (an unverifiable quote costs a point), a very short answer can't score
above 2, and the overall score is computed here."""

from __future__ import annotations

from typing import Any

from ai_coach import prompts
from ai_coach.capabilities.drills import rubrics
from ai_coach.capabilities.drills.schemas import DrillArgs, DrillFeedbackOut, ScenarioOut
from ai_coach.domain.entities import CapabilityResult, Card
from ai_coach.models import DrillSession
from platform_core.errors import Conflict, ValidationFailed
from platform_core.host import billing
from platform_core.llm import gateway as ai
from platform_core.security.actor import ActorRef, user_id


def drill_dict(d: DrillSession) -> dict[str, Any]:
    spec = rubrics.DRILLS[d.kind]
    last = d.turns[-1] if d.turns else {}
    return {"id": str(d.pk), "kind": d.kind, "title": spec["title"], "brief": spec["brief"], "role": d.role,
            "scenario": d.scenario, "turns": d.turns, "status": d.status, "overall": d.overall,
            "dimensions": spec["dimensions"], "max_turns": rubrics.MAX_TURNS,
            "prompt": "" if d.status == "done" else (last.get("feedback", {}).get("next_prompt") if last
                                                     else d.scenario.get("opening", ""))}


def start(actor: ActorRef, args: DrillArgs, profile: dict[str, Any]) -> DrillSession:
    kind = args.kind if args.kind in rubrics.DRILLS else rubrics.match(f"{args.kind} {args.focus}")
    if not kind:
        raise ValidationFailed("Pick a drill: " + ", ".join(rubrics.DRILLS))
    role = args.role or profile.get("target_role") or "your target role"
    spec = rubrics.DRILLS[kind]
    with billing.reserve(actor, "coach"):
        out = ai.generate(actor, prompts.DRILL_SCENARIO, {"drill": {"title": spec["title"], "brief": spec["brief"]},
                                                           "role": role, "focus": args.focus, "profile": profile},
                          ScenarioOut)
    return DrillSession.objects.create(user_id=user_id(actor), kind=kind, role=role[:120],
                                       scenario=out.model_dump())


def _norm(text: str) -> str:
    return " ".join(text.lower().split())


def check(out: DrillFeedbackOut, answer: str, dimensions: list[str]) -> dict[str, Any]:
    words = len(answer.split())
    said = _norm(answer)
    given = {s.dimension.lower(): s for s in out.scores}
    scores: list[dict[str, Any]] = []
    notes: list[str] = []
    for dim in dimensions:
        s = given.get(dim)
        score, quote = (s.score, s.quote) if s else (1, "")
        if quote and _norm(quote) not in said:
            score, quote = max(1, score - 1), ""
            notes.append(f"{dim}: the quoted words weren't in the answer (-1)")
        if words < rubrics.MIN_WORDS and score > 2:
            score = 2
            notes.append(f"{dim}: capped at 2 - the answer was very short")
        scores.append({"dimension": dim, "score": score, "quote": quote})
    return {"scores": scores, "score": round(sum(s["score"] for s in scores) / len(scores) * 20),
            "went_well": out.went_well, "improve": out.improve, "stronger_response": out.stronger_response,
            "next_prompt": out.next_prompt, "adjustments": notes}


def answer(actor: ActorRef, d: DrillSession, text: str) -> DrillSession:
    if d.status == "done":
        raise Conflict("This drill is finished - start a new one.")
    spec = rubrics.DRILLS[d.kind]
    prompt = drill_dict(d)["prompt"]
    last = len(d.turns) + 1 >= rubrics.MAX_TURNS
    with billing.reserve(actor, "coach"):
        out = ai.generate(actor, prompts.DRILL_FEEDBACK, {
            "drill": {"title": spec["title"], "brief": spec["brief"]}, "scenario": d.scenario,
            "conversation": [{"prompt": t["prompt"], "answer": t["answer"]} for t in d.turns],
            "prompt": prompt, "answer": text, "dimensions": spec["dimensions"], "last_turn": last}, DrillFeedbackOut)
    feedback = check(out, text, list(spec["dimensions"]))
    if last:
        feedback["next_prompt"] = ""
    d.turns = [*d.turns, {"prompt": prompt, "answer": text, "feedback": feedback}]
    if last:
        d.status = "done"
        d.overall = round(sum(t["feedback"]["score"] for t in d.turns) / len(d.turns), 1)
    d.save(update_fields=["turns", "status", "overall", "updated_at"])
    return d


def run(actor: ActorRef, args: dict[str, Any], context: dict[str, Any]) -> CapabilityResult:
    profile = context.get("profile", {})
    raw_kind, focus = str(args.get("kind") or ""), str(args.get("focus") or "")[:300]
    a = DrillArgs(kind=raw_kind if raw_kind in rubrics.DRILLS else rubrics.match(f"{raw_kind} {focus}"),
                  role=str(args.get("role") or "")[:120], focus=focus)
    if a.kind not in rubrics.DRILLS:
        names = ", ".join(k["title"] for k in rubrics.kinds())
        return CapabilityResult(capability="drill", status="needs_info", text=f"Which drill? I can run: {names}.",
                                cards=[Card(type="drill_choices", data={"choices": rubrics.kinds()})])
    d = start(actor, a, profile)
    data = drill_dict(d)
    return CapabilityResult(capability="drill", text=f"**{data['title']}** - {d.scenario['setting']} You're talking "
                            f"to {d.scenario['counterpart']}. Answer in the card below; I'll score each reply.",
                            cards=[Card(type="drill", data=data)], data={"drill_id": str(d.pk)})
