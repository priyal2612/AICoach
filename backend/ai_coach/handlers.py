"""Events the Coach consumes. interview.completed carries ids only; the Coach asks AI Interview for the limited
summary it is authorised to see, keeps a copy for guidance, and - for interviews it launched - posts it back into
the conversation the interview came from. Idempotent: a redelivered event changes nothing."""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from ai_coach.integrations.interview_client import client
from ai_coach.models import Conversation, InterviewSummary, Message
from platform_core.messaging.events import subscribe
from platform_core.security.actor import ActorRef

log = logging.getLogger("ai_coach")


@subscribe("interview.completed")
def on_interview_completed(payload: dict[str, Any]) -> None:
    uid = UUID(payload["user_id"])
    actor = ActorRef.user(uid)
    summary = client().report_summary(actor, UUID(payload["session_id"]))
    if summary is None:
        return
    conversation = None
    ref = payload.get("source_ref", "")
    if payload.get("source") == "coach" and ref.startswith("coach_conversation:"):
        conversation = Conversation.objects.filter(pk=ref.split(":", 1)[1], user_id=uid).first()
    _, created = InterviewSummary.objects.update_or_create(
        session_id=summary.session_id,
        defaults={"user_id": uid, "conversation": conversation, "role": summary.role,
                  "assessment_mode": summary.assessment_mode, "overall": summary.overall,
                  "strengths": summary.strengths, "improvements": summary.improvements,
                  "practice_topics": summary.practice_topics})
    if created and conversation is not None:
        score = f"{summary.overall:.0f}/100" if summary.overall is not None else "ready"
        text = (f"Your {summary.role} interview is done - overall **{score}** (an estimate). "
                + (f"Work on next: {summary.improvements[0]}. " if summary.improvements else "")
                + "Want a roadmap for the weak spots, or practice questions on them?")
        Message.objects.create(conversation=conversation, role="assistant", content=text,
                               cards=[{"type": "interview_summary", "data": summary.model_dump(mode="json")}])
