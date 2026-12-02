"""Erase a person's AI Interview data: sessions with their turns, reports, consents, proctoring data and
recordings, and every stored file (recordings, transcripts, reports, proctoring reports, resumes: each kind's
<kind>/<user>/ folder in GCS). In KonnectNXT: @eraser("ai_interview", models=[InterviewSession])."""

from __future__ import annotations

from uuid import UUID

from ai_interview.models import InterviewSession, Recording
from platform_core.storage import object_store


def erase(user_id: UUID | None) -> dict[str, int]:
    if user_id is None:
        return {}
    for rec in Recording.objects.filter(session__user_id=user_id).exclude(storage_key=""):
        object_store.delete(rec.storage_key)  # older recordings may sit outside the folder
    files = sum(object_store.delete_prefix(f"{kind}/{user_id}/") for kind in object_store.KINDS)
    _, deleted = InterviewSession.objects.filter(user_id=user_id).delete()
    return {**dict(deleted), "stored_files": files}
