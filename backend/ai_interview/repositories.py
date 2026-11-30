"""Reads of AI Interview's own tables, owner-scoped where a candidate is involved."""

from __future__ import annotations

from uuid import UUID

from django.db.models import QuerySet

from ai_interview.models import InterviewSession, Turn
from platform_core.errors import NotFound
from platform_core.security.actor import ActorRef


def session_for(actor: ActorRef, session_id: UUID | str, *, lock: bool = False) -> InterviewSession:
    """The candidate's own session; background jobs (a system actor) may act on any session."""
    qs: QuerySet[InterviewSession] = InterviewSession.objects.all()
    if lock:
        qs = qs.select_for_update()
    if actor.is_user and actor.id is not None:
        qs = qs.filter(user_id=actor.id)
    elif not (actor.is_system and actor.reason == "background"):
        raise NotFound()
    try:
        return qs.get(pk=session_id)
    except (InterviewSession.DoesNotExist, ValueError, TypeError):
        raise NotFound() from None


def live_turns(session: InterviewSession) -> QuerySet[Turn]:
    return session.turns.exclude(status=Turn.Status.CANCELLED)


def current_turn(session: InterviewSession) -> Turn | None:
    """The question waiting for an answer, if any."""
    if session.status not in (InterviewSession.Status.AWAITING_ANSWER, InterviewSession.Status.PAUSED):
        return None
    return live_turns(session).filter(status=Turn.Status.ASKED).order_by("-n").first()


def answered_count(session: InterviewSession) -> int:
    return live_turns(session).exclude(status__in=[Turn.Status.ASKED, Turn.Status.SKIPPED]).count()


def next_number(session: InterviewSession) -> int:
    last = session.turns.order_by("-n").values_list("n", flat=True).first()
    return (last or 0) + 1
