"""Decides what comes after an answer. The model *suggests* the next move (QuickEvaluation.next_move: follow_up,
next or wrap_up) like an interviewer would; this code decides, with limits the model can't change:

    budget          question_limit is the number of planned questions asked, follow-ups included; when it is used
                    up the remaining planned topics are skipped
    added questions the questions added at setup (plan topics of kind "custom") are always asked, after the planned
                    ones, whatever the budget or an early wrap-up; follow-ups on them don't use the budget
    follow_up       only with a written follow-up and at most MAX_FOLLOW_UPS_PER_TOPIC per topic
    wrap_up         ends the planned part early, only after MIN_QUESTIONS_BEFORE_WRAP_UP main questions and 60 %
    open-ended      no budget and no wrap-up: when the topics run out more are planned (graph.advance); only the
                    candidate ends the interview
    off-topic       an answer the evaluator marks off_topic (jokes, unrelated talk) doesn't use the budget: the
                    interviewer warns and asks the same question again (graph.redirect)
"""

from __future__ import annotations

import math
from typing import Literal

from ai_interview.domain.policies import MAX_FOLLOW_UPS_PER_TOPIC, MIN_QUESTIONS_BEFORE_WRAP_UP
from ai_interview.models import InterviewSession, Turn
from ai_interview.modes.conversational.planner import CUSTOM
from ai_interview.modes.conversational.schemas import QuickEvaluation
from ai_interview.repositories import live_turns

Decision = Literal["follow_up", "next", "complete"]


def is_custom(topic: dict[str, str]) -> bool:
    return topic.get("kind") == "custom"


def planned_asked(session: InterviewSession) -> int:
    not_answers = ["off_topic", "background"]  # asked again: they don't use the budget
    return live_turns(session).exclude(topic__startswith=CUSTOM).exclude(evaluation__relevance__in=not_answers).count()


def may_wrap_up(session: InterviewSession) -> bool:
    main = live_turns(session).filter(kind=Turn.Kind.QUESTION).exclude(status=Turn.Status.ASKED) \
        .exclude(topic__startswith=CUSTOM).count()
    return main >= max(MIN_QUESTIONS_BEFORE_WRAP_UP, math.ceil(0.6 * session.question_limit))


def next_index(session: InterviewSession, topic_index: int, skip_planned: bool = False) -> int | None:
    """The next topic to ask, or None: planned topics only while the budget lasts (and no wrap-up), added ones
    always."""
    skip = not session.open_ended and (skip_planned or planned_asked(session) >= session.question_limit)
    for i in range(topic_index + 1, len(session.plan)):
        if is_custom(session.plan[i]) or not skip:
            return i
    return None


def choose(session: InterviewSession, evaluation: QuickEvaluation, topic_index: int,
           follow_ups: int) -> tuple[Decision, bool]:
    """(decision, skip_planned). skip_planned: the interviewer wrapped up the planned part early."""
    topic = session.plan[topic_index]
    room = session.open_ended or is_custom(topic) or planned_asked(session) < session.question_limit
    if (evaluation.next_move == "follow_up" and evaluation.follow_up_question.strip()
            and follow_ups < MAX_FOLLOW_UPS_PER_TOPIC and room):
        return "follow_up", False
    if session.open_ended:  # only the candidate ends it; graph.advance plans more topics when needed
        return "next", False
    skip_planned = evaluation.next_move == "wrap_up" and may_wrap_up(session)
    if next_index(session, topic_index, skip_planned) is None:
        return "complete", skip_planned
    return "next", skip_planned
