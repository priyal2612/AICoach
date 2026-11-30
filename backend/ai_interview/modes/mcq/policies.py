"""MCQ rules: adaptive difficulty, timing and points. All deterministic."""

from __future__ import annotations

from ai_interview.domain.policies import MCQ_SECONDS_PER_QUESTION
from ai_interview.models import InterviewSession

LEVELS = ("easy", "medium", "hard")
POINTS = {"easy": 1, "medium": 2, "hard": 3}


def start_level(session: InterviewSession) -> str:
    return {"junior": "easy", "mid": "medium", "senior": "medium"}.get(session.seniority, "medium")


def next_level(level: str, correct: bool) -> str:
    """One step harder after a right answer, one step easier after a wrong one."""
    i = LEVELS.index(level) if level in LEVELS else 1
    return LEVELS[min(i + 1, 2)] if correct else LEVELS[max(i - 1, 0)]


def seconds_for(session: InterviewSession, level: str) -> int | None:
    """Practice is untimed; an assessment has a deadline per question."""
    return MCQ_SECONDS_PER_QUESTION[level] if session.purpose == InterviewSession.Purpose.ASSESSMENT else None


def session_seconds(session: InterviewSession) -> int | None:
    if session.purpose != InterviewSession.Purpose.ASSESSMENT:
        return None
    return session.question_limit * MCQ_SECONDS_PER_QUESTION["medium"] + 60
