"""Recordings of video and voice interviews, made in the candidate's browser and uploaded in order, piece by piece,
while the interview runs. Only with recording consent; opened only through an audited, expiring link; deleted
after the retention period or when consent is withdrawn.

    append_chunk(actor, session, seq, bytes)   the next piece (in order; a repeat is ignored; the last pieces may
                                                arrive up to FINAL_PIECES_S after the interview ended)
    finish(actor, session)                      the browser stopped recording -> ready
    close_open(session)                         the interview ended: whatever arrived is kept as the recording
    links(actor, session)                       signed links for the candidate (audited)
    delete_expired()                            the retention job

A browser-made recording can be cut short by the candidate (closing the tab); it suits practice and consented
self-review. Assessments that need a tamper-resistant recording need a server-side recorder (a media server).
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from uuid import UUID

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from ai_interview.domain import lifecycle
from ai_interview.models import Consent, InterviewSession, Recording
from ai_interview.repositories import session_for
from ai_interview.storage_names import session_key
from platform_core.errors import Conflict, ValidationFailed
from platform_core.security import audit
from platform_core.security.actor import ActorRef
from platform_core.storage import object_store
from platform_core.storage.signed_access import signed_url

MAX_CHUNK_BYTES = 8 * 1024 * 1024
MAX_RECORDING_BYTES = 600 * 1024 * 1024
FINAL_PIECES_S = 120  # the last answer ends the interview before the browser has sent its last piece


def consented(session: InterviewSession) -> bool:
    return session.recording_enabled and Consent.objects.filter(
        session=session, kind=Consent.Kind.RECORDING, granted=True, withdrawn_at__isnull=True).exists()


def storage_key(session: InterviewSession) -> str:
    return session_key(session, "recording", "webm")


def append_chunk(actor: ActorRef, session_id: UUID | str, seq: int, data: bytes) -> dict[str, Any]:
    if len(data) > MAX_CHUNK_BYTES:
        raise ValidationFailed("That recording piece is too large.")
    with transaction.atomic():
        session = session_for(actor, session_id, lock=True)
        if not consented(session):
            raise Conflict("This interview isn't being recorded (no recording consent).", reason="no_consent")
        running = session.status in lifecycle.RUNNING | {InterviewSession.Status.PAUSED}
        ended = session.ended_at
        just_ended = ended is not None and timezone.now() - ended < timedelta(seconds=FINAL_PIECES_S)
        if not (running or just_ended):
            raise Conflict("The interview isn't running.", reason="not_running")
        S = Recording.Status
        rec = session.recordings.filter(status__in=[S.RECORDING] if running else [S.RECORDING, S.READY, S.FAILED]
                                        ).order_by("-created_at").first()
        if rec is None and not running:
            raise Conflict("The interview isn't running.", reason="not_running")
        if rec is None:
            rec = Recording.objects.create(
                session=session, kind="video" if session.interaction_channel == "video" else "audio",
                storage_key=storage_key(session),
                expires_at=timezone.now() + timedelta(days=settings.AI_INTERVIEW_RETENTION_DAYS["recording"]))
        if seq < rec.chunks:  # a retried piece we already have
            return {"recording_id": str(rec.pk), "chunks": rec.chunks}
        if seq != rec.chunks:
            raise Conflict(f"Expected piece {rec.chunks}, got {seq}.", reason="out_of_order", expected=rec.chunks)
        if rec.size_bytes + len(data) > MAX_RECORDING_BYTES:
            raise ValidationFailed("The recording is too long.")
    # The file is written outside the transaction: a slow disk (or a synced folder) must not hold the database's
    # write lock while a spoken answer is waiting for it. The browser sends pieces one at a time, in order.
    object_store.append_bytes(rec.storage_key, data, "video/webm" if rec.kind == "video" else "audio/webm")
    with transaction.atomic():
        rec = Recording.objects.select_for_update().get(pk=rec.pk)
        rec.chunks, rec.size_bytes = rec.chunks + 1, rec.size_bytes + len(data)
        if rec.status == S.FAILED:  # closed empty, then its first piece arrived late
            rec.status = S.READY
        rec.save(update_fields=["chunks", "size_bytes", "status", "updated_at"])
    return {"recording_id": str(rec.pk), "chunks": rec.chunks}


def finish(actor: ActorRef, session_id: UUID | str) -> dict[str, Any]:
    session = session_for(actor, session_id)
    close_open(session)
    rec = session.recordings.exclude(status=Recording.Status.DELETED).order_by("-created_at").first()
    return {"recording_id": str(rec.pk) if rec else None, "status": rec.status if rec else None}


def close_open(session: InterviewSession) -> None:
    """Keep what arrived (an empty recording is dropped)."""
    for rec in session.recordings.filter(status=Recording.Status.RECORDING):
        rec.status = Recording.Status.READY if rec.chunks else Recording.Status.FAILED
        rec.save(update_fields=["status", "updated_at"])


def links(actor: ActorRef, session_id: UUID | str) -> list[dict[str, object]]:
    session = session_for(actor, session_id)
    out = []
    for rec in session.recordings.filter(status=Recording.Status.READY):
        audit.record(actor, "view_recording", f"ai_interview.recording:{rec.pk}", reason="candidate playback")
        out.append({"id": str(rec.pk), "kind": rec.kind, "expires_at": rec.expires_at,
                    "url": signed_url(rec.storage_key, max_age_s=600)})
    return out


def withdraw_consent(actor: ActorRef, session_id: UUID | str) -> None:
    """The candidate withdrew recording consent: stop accepting pieces and delete what was stored."""
    session = session_for(actor, session_id)
    Consent.objects.filter(session=session, kind=Consent.Kind.RECORDING).update(withdrawn_at=timezone.now())
    for rec in session.recordings.exclude(status=Recording.Status.DELETED):
        _delete(rec, actor, "consent withdrawn")


def _delete(rec: Recording, actor: ActorRef, reason: str) -> None:
    if rec.storage_key:
        object_store.delete(rec.storage_key)
    rec.status = Recording.Status.DELETED
    rec.save(update_fields=["status", "updated_at"])
    audit.record(actor, "delete", f"ai_interview.recording:{rec.pk}", reason=reason)


def delete_expired() -> int:
    system = ActorRef.system("retention")
    expired = list(Recording.objects.filter(expires_at__lte=timezone.now()).exclude(status=Recording.Status.DELETED))
    for rec in expired:
        _delete(rec, system, "retention period ended")
    return len(expired)
