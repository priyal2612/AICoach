"""Writes the next question for a planned topic (one model call). The interviewer's spoken line is the reaction to
the last answer followed by the question."""

from __future__ import annotations

from ai_interview import prompts
from ai_interview.models import InterviewSession, Turn
from ai_interview.modes.conversational.schemas import QuestionOut
from ai_interview.repositories import live_turns
from ai_interview.tools.context_tools import candidate_context
from platform_core.llm import gateway as ai
from platform_core.security.actor import ActorRef


def next_question(actor: ActorRef, session: InterviewSession, topic: dict[str, str],
                  last: Turn | None = None) -> QuestionOut:
    payload = {**candidate_context(session), "topic": topic,
               "asked": [t.question for t in live_turns(session)][-12:]}
    if last is not None and last.answer:
        payload["last_answer"] = last.answer[:4000]
    return ai.generate(actor, prompts.QUESTION, payload, QuestionOut)
