"""What the Coach does with the AI Interview service's webhooks (POST /api/v1/coach/interview-webhook, signed; the
view checks the signature). Only `interview.completed` matters: the Coach keeps a short summary of the report for
guidance and, for an interview it launched, posts it back into the conversation the interview came from.
Idempotent: a redelivered event changes nothing."""

from __future__ import annotations

import logging
from typing import Any

from ai_coach.models import Conversation, InterviewSummary, Message

log = logging.getLogger("ai_coach")


def on_interview_event(event: dict[str, Any]) -> None:
    if event.get("event") != "interview.completed":
        return
    data = event.get("data") or {}
    meta = data.get("metadata") or event.get("metadata") or {}
    uid, interview_id = meta.get("user_id"), data.get("interview_id") or event.get("interview_id")
    if meta.get("source") != "coach" or not uid or not interview_id:
        log.info("interview webhook ignored: not a Coach interview", extra={"interview": interview_id})
        return
    report = data.get("report") or {}
    conversation = Conversation.objects.filter(pk=str(meta.get("coach_conversation") or ""), user_id=uid).first() \
        if meta.get("coach_conversation") else None
    summary, created = InterviewSummary.objects.update_or_create(
        session_id=str(interview_id)[:64],
        defaults={"user_id": uid, "conversation": conversation, "role": str(data.get("role", ""))[:120],
                  "assessment_mode": "mock" if data.get("mock") else "interview", "overall": report.get("overall"),
                  "strengths": list(report.get("strengths") or [])[:5],
                  "improvements": list(report.get("improvements") or [])[:5],
                  "practice_topics": list(report.get("practice_topics") or [])[:8]})
    if created and conversation is not None:
        score = f"{summary.overall:.0f}/100" if summary.overall is not None else "ready"
        text = (f"Your {summary.role} interview is done - overall **{score}** (an estimate). "
                + (f"Work on next: {summary.improvements[0]}. " if summary.improvements else "")
                + "Want a roadmap for the weak spots, or practice questions on them?")
        Message.objects.create(conversation=conversation, role="assistant", content=text,
                               cards=[{"type": "interview_summary",
                                       "data": {"session_id": summary.session_id, "role": summary.role,
                                                "overall": summary.overall, "strengths": summary.strengths,
                                                "improvements": summary.improvements,
                                                "practice_topics": summary.practice_topics}}])
