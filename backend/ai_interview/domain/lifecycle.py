"""The interview lifecycle: the ONLY place that decides which state changes are allowed.

    configured ──consents──▶ ready ──start──▶ active ──question asked──▶ awaiting_answer
                                                ▲                            │ answer
                                                └── next question / ◀── evaluating
                                                    follow-up            │ no more questions
                                                                         ▼
                                     completing ──▶ report_generating ──▶ completed

    Side exits: active/awaiting_answer/evaluating ⇄ paused (candidate); any open state ──▶ cancelled | expired |
    failed. A candidate who drops off (closed tab, lost network) simply goes idle: the sweeper completes or
    expires the session after the idle timeout.

The graph and the services ask transition(); a disallowed change raises Conflict. Every change bumps the session's
version (optimistic lock) and writes a SessionEvent, in the caller's transaction.
"""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from ai_interview.models import InterviewSession, SessionEvent
from platform_core.database.locking import bump_version
from platform_core.errors import Conflict
from platform_core.security.actor import ActorRef

S = InterviewSession.Status
RUNNING = {S.ACTIVE, S.AWAITING_ANSWER, S.EVALUATING}
TERMINAL = {S.COMPLETED, S.CANCELLED, S.EXPIRED, S.FAILED}
OPEN = set(S) - TERMINAL

ALLOWED: dict[str, set[str]] = {
    S.CONFIGURED: {S.READY, S.CANCELLED, S.EXPIRED},
    S.READY: {S.ACTIVE, S.CANCELLED, S.EXPIRED},
    S.ACTIVE: {S.AWAITING_ANSWER, S.COMPLETING, S.PAUSED, S.CANCELLED, S.EXPIRED, S.FAILED},
    S.AWAITING_ANSWER: {S.EVALUATING, S.COMPLETING, S.PAUSED, S.CANCELLED, S.EXPIRED, S.FAILED},
    S.EVALUATING: {S.ACTIVE, S.AWAITING_ANSWER, S.COMPLETING, S.PAUSED, S.CANCELLED, S.EXPIRED,
                   S.FAILED},
    S.PAUSED: {S.ACTIVE, S.AWAITING_ANSWER, S.EVALUATING, S.COMPLETING, S.CANCELLED, S.EXPIRED},
    S.COMPLETING: {S.REPORT_GENERATING, S.FAILED},
    S.REPORT_GENERATING: {S.COMPLETED, S.FAILED},
    S.COMPLETED: set(),
    S.CANCELLED: set(),
    S.EXPIRED: set(),
    S.FAILED: {S.REPORT_GENERATING},  # an operator may retry a failed report (runbook)
}


def can(session: InterviewSession, to: str) -> bool:
    return to in ALLOWED.get(session.status, set())


def transition(session: InterviewSession, to: str, actor: ActorRef, reason: str = "",
               **changes: object) -> InterviewSession:
    """Move `session` to `to` if allowed and nobody changed it meanwhile. Extra field `changes` are saved with it."""
    if session.status == to and not changes:
        return session
    if session.status != to and not can(session, to):  # staying put with changes is a touch, always allowed
        raise Conflict(f"The interview is {session.status}; it can't become {to}.", reason="invalid_transition",
                       state=session.status)
    previous = session.status
    now = timezone.now()
    fields: dict[str, object] = {"status": to, "last_activity_at": now, **changes}
    if to in TERMINAL:
        fields.setdefault("ended_at", now)
        fields.setdefault("end_reason", reason or to)
    with transaction.atomic():
        bump_version(session, session.version, **fields)
        SessionEvent.objects.create(session=session, from_status=previous, to_status=to, reason=reason[:120],
                                    actor_kind=str(actor.kind))
    return session
