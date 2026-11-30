"""Builds each step's context from domain/policies.py CONTEXT: a capability gets only what it needs. The resume is
fetched by the resume capabilities themselves; prior results are limited to the capabilities it depends on."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from django.conf import settings

from ai_coach.domain import policies
from ai_coach.models import Conversation, InterviewSummary
from platform_core.host.context import get_snapshot
from platform_core.security.actor import ActorRef, user_id


def recent_turns(conversation: Conversation, before_message_id: UUID | str | None = None) -> list[dict[str, str]]:
    msgs = conversation.messages.order_by("-created_at", "-id")
    if before_message_id is not None:
        msgs = msgs.exclude(pk=before_message_id)
    return [{"role": m.role, "content": m.content[:1500]}
            for m in reversed(list(msgs[: settings.AI_COACH_HISTORY_TURNS]))]


def build(actor: ActorRef, need: str, *, conversation: Conversation, message: str,
          message_id: UUID | str | None = None, prior: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    wanted = policies.CONTEXT[need]
    ctx: dict[str, Any] = {"message": message}
    if "profile" in wanted:
        ctx["profile"] = get_snapshot(actor)
    if "conversation" in wanted:
        ctx["conversation"] = recent_turns(conversation, message_id)
    if "interview_summaries" in wanted:
        ctx["interview_summaries"] = [
            {"role": s.role, "mode": s.assessment_mode, "overall": s.overall, "improvements": s.improvements}
            for s in InterviewSummary.objects.filter(user_id=user_id(actor)).order_by("-created_at")[:3]]
    deps = policies.DEPENDS_ON.get(need, set())
    ctx["prior"] = {k: v for k, v in (prior or {}).items() if k in deps}
    return ctx
