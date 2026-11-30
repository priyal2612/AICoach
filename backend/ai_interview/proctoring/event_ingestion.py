"""Receives batches of browser/device signals during a proctored session. Ignored (not stored) unless proctoring is
active for the session; video-only signals are ignored for other channels; bounded per session.

Accepted while the interview runs or is paused, and for FINAL_BATCH_S after it ends: the browser sends its last
batch (a switch-away that ended with the final answer, the closing seconds) when the page closes the interview, and
by then the session is already completing - those events used to be dropped."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from django.db import transaction
from django.utils import timezone

from ai_interview.domain import lifecycle
from ai_interview.models import InterviewSession, ProctoringEvent
from ai_interview.proctoring import consent, review_flags
from ai_interview.proctoring.policies import MAX_EVENTS_PER_SESSION, VIDEO_ONLY
from ai_interview.repositories import session_for
from platform_core.security.actor import ActorRef

FINAL_BATCH_S = 120  # as recordings' last pieces (recording_service.FINAL_PIECES_S)
S = InterviewSession.Status
ACCEPTING = lifecycle.RUNNING | {S.PAUSED, S.COMPLETING, S.REPORT_GENERATING}


def _when(value: str) -> datetime:
    now = timezone.now()
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return now
    if parsed.tzinfo is None or abs((now - parsed).total_seconds()) > 3600:  # a wildly wrong client clock
        return now
    return parsed


def accepting(session: InterviewSession) -> bool:
    if session.status in ACCEPTING:
        return True
    ended = session.ended_at
    if session.status != S.COMPLETED or ended is None:
        return False
    return (timezone.now() - ended).total_seconds() < FINAL_BATCH_S


def ingest(actor: ActorRef, session_id: UUID | str, events: list[dict[str, Any]]) -> dict[str, int]:
    session = session_for(actor, session_id)
    if not consent.active(session) or not accepting(session):
        return {"stored": 0, "flags": 0}
    room = max(0, MAX_EVENTS_PER_SESSION - session.proctoring_events.count())
    keep = [e for e in events if session.interaction_channel == "video" or e["kind"] not in VIDEO_ONLY][:room]
    with transaction.atomic():
        ProctoringEvent.objects.bulk_create([
            ProctoringEvent(session=session, kind=e["kind"], at=_when(e["at"]), duration_ms=e.get("duration_ms", 0))
            for e in keep])
        flags = review_flags.evaluate(session)
    return {"stored": len(keep), "flags": len(flags)}
