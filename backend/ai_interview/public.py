"""AI Interview's public interface: the only part of this app other modules may import (import-linter enforces it).
Every function takes the acting ActorRef first and returns contracts from domain/entities.py - never models.

The standalone Interview UI reaches the same application services through the HTTP API, so an interview started
by the Coach and one started directly are the same thing.

    preview_interview    validate a configuration; its credits and required consents (creates nothing)
    create_interview     validate the configuration, hold credits, create the session (idempotent per key)
    record_consents      the candidate's consents (recording, proctoring, AI processing)
    start_interview      ask the first question
    get_session          the session with its current question
    submit_answer        answer the current question (idempotent per key; stale turns are rejected)
    cancel_turn          withdraw a question the candidate interrupted
    get_report_summary   the limited, authorized summary other modules may show (None until it is ready)
    interview_url        where the candidate continues in the Interview UI
"""

from __future__ import annotations

from uuid import UUID

from ai_interview.application import answer_service, report_service, session_service
from ai_interview.domain.entities import (
    CreateInterview,
    InterviewConfig,
    InterviewPreview,
    QuestionView,
    ReportSummary,
    SessionView,
    TurnResult,
)
from platform_core.security.actor import ActorRef

__all__ = ["CreateInterview", "InterviewConfig", "InterviewPreview", "QuestionView", "ReportSummary", "SessionView",
           "TurnResult", "cancel_turn", "create_interview", "get_report_summary", "get_session", "interview_url",
           "preview_interview", "record_consents", "start_interview", "submit_answer"]


def preview_interview(actor: ActorRef, config: InterviewConfig) -> InterviewPreview:
    return session_service.preview(actor, config)


def create_interview(actor: ActorRef, request: CreateInterview) -> SessionView:
    return session_service.create(actor, request)


def record_consents(actor: ActorRef, session_id: UUID, granted: list[str]) -> SessionView:
    return session_service.record_consents(actor, session_id, granted)


def start_interview(actor: ActorRef, session_id: UUID) -> SessionView:
    return session_service.start(actor, session_id)


def get_session(actor: ActorRef, session_id: UUID) -> SessionView:
    from ai_interview.repositories import session_for

    return session_service.view(session_for(actor, session_id))


def submit_answer(actor: ActorRef, session_id: UUID, turn_id: UUID, *, idempotency_key: str, text: str = "",
                  option: int | None = None) -> TurnResult:
    return answer_service.submit_answer(actor, session_id, turn_id, key=idempotency_key, text=text, option=option)


def cancel_turn(actor: ActorRef, session_id: UUID, turn_id: UUID, reason: str = "candidate interrupted") -> TurnResult:
    return answer_service.cancel_turn(actor, session_id, turn_id, reason)


def get_report_summary(actor: ActorRef, session_id: UUID) -> ReportSummary | None:
    return report_service.summary(actor, session_id)


def interview_url(session_id: UUID) -> str:
    """The Interview UI route for a session (apps/web: features/ai-interview)."""
    return f"/interview/sessions/{session_id}"
