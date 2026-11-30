"""Events AI Interview publishes (through the outbox). Payloads carry ids and a limited summary only; a consumer
that needs more asks ai_interview.public, which checks authorization. JSON Schemas: contracts/events/."""

from __future__ import annotations

from typing import Any

from ai_interview.models import InterviewSession
from platform_core.messaging.events import publish

INTERVIEW_COMPLETED = "interview.completed"


def interview_completed(session: InterviewSession, overall: float | None) -> None:
    """Published once per session (the key dedupes), in the transaction that marks the report ready."""
    payload: dict[str, Any] = {
        "event": INTERVIEW_COMPLETED, "version": 1, "session_id": str(session.pk), "user_id": str(session.user_id),
        "assessment_mode": session.assessment_mode, "purpose": session.purpose, "role": session.role,
        "source": session.source, "source_ref": session.source_ref, "overall": overall,
        "completed_at": session.ended_at.isoformat() if session.ended_at else None,
    }
    publish(INTERVIEW_COMPLETED, f"{INTERVIEW_COMPLETED}:{session.pk}", payload)
