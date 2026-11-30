"""Export a person's AI Interview data (data portability). In KonnectNXT: @exporter("ai_interview")."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from ai_interview.models import InterviewSession


def export(user_id: UUID | None) -> dict[str, Any]:
    if user_id is None:
        return {}
    out = []
    for s in InterviewSession.objects.filter(user_id=user_id).order_by("created_at"):
        report = getattr(s, "report", None)
        out.append({
            "id": str(s.pk), "status": s.status, "mode": s.assessment_mode, "channel": s.interaction_channel,
            "purpose": s.purpose, "role": s.role, "created_at": s.created_at.isoformat(),
            "turns": [{"n": t.n, "question": t.question, "options": t.options, "answer": t.answer,
                       "answer_option": t.answer_option, "score": t.score, "evaluation": t.evaluation}
                      for t in s.turns.all()],
            "consents": [{"kind": c.kind, "granted": c.granted, "text_version": c.text_version}
                         for c in s.consents.all()],
            "report": None if report is None else {"overall": report.overall, "summary": report.summary,
                                                   "dimensions": report.dimensions},
            "proctoring_flags": [{"rule": f.rule, "status": f.status, "summary": f.summary}
                                 for f in s.review_flags.all()],
        })
    return {"interviews": out}
