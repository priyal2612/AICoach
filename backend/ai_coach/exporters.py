"""Export a person's AI Coach data (data portability). In KonnectNXT: @exporter("ai_coach")."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from ai_coach.capabilities.drills.service import drill_dict
from ai_coach.capabilities.plan import intake
from ai_coach.capabilities.plan.service import block_dict
from ai_coach.capabilities.resume_builder.service import draft_dict
from ai_coach.capabilities.resume_checker.service import check_dict
from ai_coach.capabilities.roadmap.service import roadmap_dict
from ai_coach.models import (
    CalendarBlock,
    CoachPreferences,
    Conversation,
    DrillSession,
    InterviewSummary,
    ResumeCheck,
    ResumeDraft,
    Roadmap,
)


def export(user_id: UUID | None) -> dict[str, Any]:
    if user_id is None:
        return {}
    mine = {"user_id": user_id}
    return {
        "conversations": [{"id": str(c.pk), "title": c.title,
                           "messages": [{"role": m.role, "content": m.content, "created_at": m.created_at.isoformat()}
                                        for m in c.messages.all()]}
                          for c in Conversation.objects.filter(**mine).order_by("created_at")],
        "roadmaps": [roadmap_dict(r) for r in Roadmap.objects.filter(**mine)],
        "resume_checks": [check_dict(r) for r in ResumeCheck.objects.filter(**mine)],
        "resume_drafts": [draft_dict(d) for d in ResumeDraft.objects.filter(**mine)],
        "interview_summaries": [{"session_id": str(s.session_id), "role": s.role, "overall": s.overall}
                                for s in InterviewSummary.objects.filter(**mine)],
        "preferences": intake.as_dict(CoachPreferences.objects.filter(**mine).first()),
        "calendar_blocks": [block_dict(b) for b in CalendarBlock.objects.filter(roadmap__user_id=user_id)],
        "drills": [drill_dict(d) for d in DrillSession.objects.filter(**mine)],
    }
