"""Export a person's coach data (data portability). In KonnectNXT: decorate export() with @exporter("coach") from
knxt.core.erasure and take its ErasureSubject (subject.user_id)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from coach import serializers as ser
from coach.models import Attempt, FitCheck, Interview, Memory, ResumeReview, Roadmap, Session


def export(user_id: UUID | None) -> dict[str, Any]:
    if user_id is None:
        return {}
    mine = {"user_id": user_id}
    return {
        "sessions": [{**ser.session(s), "summary": s.summary,
                      "messages": [ser.message(m) for m in s.messages.order_by("created_at", "id")]}
                     for s in Session.objects.filter(**mine).order_by("created_at")],
        "memory": [ser.memory(m) for m in Memory.objects.filter(**mine).order_by("created_at")],
        "roadmaps": [ser.roadmap(r) for r in Roadmap.objects.filter(**mine).order_by("created_at")],
        "practice_attempts": [{**ser.attempt(a), "question": a.question.question, "answer": a.answer}
                              for a in Attempt.objects.filter(**mine).select_related("question")],
        "interviews": [ser.interview(i) for i in Interview.objects.filter(**mine).order_by("created_at")],
        "fit_checks": [ser.fit(f) for f in FitCheck.objects.filter(**mine).order_by("created_at")],
        "resume_reviews": [{**ser.review(r), "resume_text": r.resume_text}
                           for r in ResumeReview.objects.filter(**mine).order_by("created_at")],
    }
