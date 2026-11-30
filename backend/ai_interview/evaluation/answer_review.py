"""Reviews each answer of a finished conversational interview (one small model call per answer, in the background).

Checks on what the model returns (it proposes, code verifies):
    evidence_quote  must appear in the answer word for word, otherwise it is dropped (no invented quotes)
    correctness     only kept for technical answers
    failure         a review that fails (model unavailable) is left out and the report says so; it never blocks
"""

from __future__ import annotations

import logging
import re

from ai_interview import prompts
from ai_interview.evaluation.schemas import AnswerReview
from ai_interview.models import InterviewSession, Turn
from ai_interview.tools.context_tools import candidate_context
from platform_core.llm import gateway as ai
from platform_core.security.actor import ActorRef

log = logging.getLogger("ai_interview")


def _norm(text: str) -> str:
    return re.sub(r"[^\w]+", " ", text.lower()).strip()


def review(actor: ActorRef, session: InterviewSession, turn: Turn, earlier: list[Turn]) -> AnswerReview | None:
    ctx = candidate_context(session)
    payload = {"role": ctx["role"], "seniority": ctx["seniority"], "job_description": ctx["job_description"],
               "resume": ctx.get("resume", ""), "question": turn.question, "topic": turn.topic,
               "answer": turn.answer[:6000],
               "earlier_answers": [{"question": t.question, "answer": t.answer[:600]} for t in earlier[-4:]]}
    try:
        out = ai.generate(actor, prompts.ANSWER_REVIEW, payload, AnswerReview)
    except ai.AIError:
        log.warning("answer review failed", extra={"session": str(session.pk), "turn": turn.n}, exc_info=True)
        return None
    if out.evidence_quote and _norm(out.evidence_quote) not in _norm(turn.answer):
        out.evidence_quote = ""  # not actually said: drop it
    if out.kind != "technical":
        out.correctness = None
    return out
