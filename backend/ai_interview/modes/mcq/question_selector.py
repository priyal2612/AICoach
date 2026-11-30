"""Picks the next MCQ question: reviewed bank items first (topic and level match, never repeated), then
unreviewed generated ones, and only when the bank has none, generates a few (tools/question_bank_tools.py)."""

from __future__ import annotations

import random

from ai_interview.models import InterviewSession, QuestionBankItem
from ai_interview.tools import question_bank_tools
from platform_core.security.actor import ActorRef


def topics_of(session: InterviewSession) -> list[str]:
    return [t.strip().lower() for t in session.topics if t.strip()] or [session.role.strip().lower()]


def pick(actor: ActorRef, session: InterviewSession, level: str, asked: list[str]) -> QuestionBankItem:
    topics = topics_of(session)
    topic = topics[len(asked) % len(topics)]
    pool = (QuestionBankItem.objects.filter(topic__in=topics, difficulty=level).exclude(pk__in=asked)
            .order_by("-reviewed", "created_at"))
    candidates = list(pool[:20])
    if not candidates:
        candidates = question_bank_tools.generate(actor, session, topic, level, exclude=asked)
    reviewed = [c for c in candidates if c.reviewed] or candidates
    return random.Random(f"{session.pk}:{len(asked)}").choice(reviewed)  # noqa: S311 - not security sensitive
