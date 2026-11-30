"""Interview Q&A preparation: bounded model calls, no agent. The same service backs the Coach and the standalone
Q&A page."""

from __future__ import annotations

from typing import Any

from ai_coach import prompts
from ai_coach.capabilities.interview_qna.schemas import AnswerFeedbackOut, QnaArgs, QuestionsOut
from ai_coach.capabilities.resume_builder.validators import unsupported_claims
from ai_coach.domain.entities import CapabilityResult, Card
from platform_core.host import billing
from platform_core.llm import gateway as ai
from platform_core.security.actor import ActorRef


def questions(actor: ActorRef, args: QnaArgs, profile: dict[str, Any]) -> QuestionsOut:
    with billing.reserve(actor, "qna"):
        return ai.generate(actor, prompts.QNA_QUESTIONS, {**args.model_dump(exclude={"question", "answer"}),
                                                          "profile": profile}, QuestionsOut)


def feedback(actor: ActorRef, args: QnaArgs) -> dict[str, Any]:
    with billing.reserve(actor, "qna"):
        out = ai.generate(actor, prompts.QNA_FEEDBACK, {"role": args.role, "question": args.question,
                                                        "answer": args.answer}, AnswerFeedbackOut)
    result = out.model_dump()
    result["unverified"] = unsupported_claims(out.improved_answer, args.answer)  # the rewrite may add nothing new
    return result


def run(actor: ActorRef, args: dict[str, Any], context: dict[str, Any]) -> CapabilityResult:
    profile = context.get("profile", {})
    args = {**args, "role": args.get("role") or profile.get("target_role") or ""}
    if not args["role"]:
        return CapabilityResult(capability="interview_qna", status="needs_info",
                                text="Which role should I prepare interview questions for?")
    a = QnaArgs.model_validate(args)
    if a.question and a.answer:
        fb = feedback(actor, a)
        return CapabilityResult(capability="interview_qna", text="Here's how to make that answer stronger.",
                                cards=[Card(type="answer_feedback", data={"question": a.question, **fb})])
    out = questions(actor, a, profile)
    return CapabilityResult(
        capability="interview_qna",
        text=f"Here are {len(out.items)} likely {a.role} interview questions with sample answers. Try answering one "
             "yourself and I'll help you improve it - or ask me to start a mock interview.",
        cards=[Card(type="qna", data={"role": a.role, "items": [i.model_dump() for i in out.items]})],
        data={"role": a.role})
