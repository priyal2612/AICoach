"""Evaluates one answer during the interview (one model call): a score, short feedback, a spoken reaction and the
suggested next move (follow up, next topic, or wrap up). The thorough, rubric-based evaluation happens later, in
the background report."""

from __future__ import annotations

from ai_interview import prompts
from ai_interview.models import InterviewSession, Turn
from ai_interview.modes.conversational.schemas import QuickEvaluation
from ai_interview.repositories import live_turns
from ai_interview.tools.context_tools import candidate_context
from platform_core.llm import gateway as ai
from platform_core.security.actor import ActorRef


def evaluate(actor: ActorRef, session: InterviewSession, turn: Turn, follow_ups: int = 0) -> QuickEvaluation:
    answered = live_turns(session).exclude(status=Turn.Status.ASKED)
    earlier = answered.exclude(pk=turn.pk).order_by("-n")[:4]
    payload = {**candidate_context(session), "question": turn.question, "topic": turn.topic,
               "answer": turn.answer[:6000], "follow_ups_on_topic": follow_ups,
               "progress": {"main_questions_answered": answered.filter(kind=Turn.Kind.QUESTION).count(),
                            "planned": session.question_limit},
               "recent": [{"question": t.question, "answer": t.answer[:800]} for t in reversed(earlier)]}
    return ai.generate(actor, prompts.EVALUATE, payload, QuickEvaluation)
