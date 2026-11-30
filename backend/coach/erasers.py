"""Erase a person's coach data: everything keyed to their user (sessions with their messages, memory, goals,
roadmaps, practice attempts, interviews, fit checks, resume reviews).

In KonnectNXT: decorate erase() with @eraser("coach", models=[...]) from knxt.core.erasure and take its
ErasureSubject (subject.user_id); the body stays the same.
"""

from __future__ import annotations

from uuid import UUID

from django.db.models import Model

from coach.models import Attempt, FitCheck, Goal, Interview, Memory, ResumeReview, Roadmap, Session

PERSONAL_MODELS: list[type[Model]] = [Session, Memory, Goal, Roadmap, Attempt, Interview, FitCheck, ResumeReview]


def erase(user_id: UUID | None) -> dict[str, int]:
    if user_id is None:
        return {}
    counts: dict[str, int] = {}
    Session.objects.filter(user_id=user_id).update(active_interview=None)
    for model in PERSONAL_MODELS:
        _, deleted = model._default_manager.filter(user_id=user_id).delete()
        for label, n in deleted.items():
            counts[label] = counts.get(label, 0) + n
    return counts
