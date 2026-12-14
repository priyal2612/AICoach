"""Erase a person's AI Coach data. In KonnectNXT: @eraser("ai_coach", models=[...])."""

from __future__ import annotations

from uuid import UUID

from ai_coach.models import (
    CoachPreferences,
    Conversation,
    DrillSession,
    InterviewSummary,
    ResumeCheck,
    ResumeDraft,
    Roadmap,
)

# a roadmap's tasks and calendar blocks go with it
PERSONAL = [Conversation, Roadmap, ResumeCheck, ResumeDraft, InterviewSummary, CoachPreferences, DrillSession]


def erase(user_id: UUID | None) -> dict[str, int]:
    if user_id is None:
        return {}
    counts: dict[str, int] = {}
    for model in PERSONAL:
        _, deleted = model._default_manager.filter(user_id=user_id).delete()  # type: ignore[misc]
        for label, n in deleted.items():
            counts[label] = counts.get(label, 0) + n
    return counts
