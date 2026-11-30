"""Erase a person's AI Interview data: sessions with their turns, reports, consents, proctoring data and
recordings (the stored files too). In KonnectNXT: @eraser("ai_interview", models=[InterviewSession])."""

from __future__ import annotations

from uuid import UUID

from ai_interview.models import InterviewSession, Recording
from platform_core.storage import object_store


def erase(user_id: UUID | None) -> dict[str, int]:
    if user_id is None:
        return {}
    for rec in Recording.objects.filter(session__user_id=user_id).exclude(storage_key=""):
        object_store.delete(rec.storage_key)
    _, deleted = InterviewSession.objects.filter(user_id=user_id).delete()
    return dict(deleted)
