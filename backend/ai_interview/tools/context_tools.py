"""The minimal candidate context the interview's model calls get: the role, the configuration, the profile snapshot
and the resume and job description the candidate gave for this interview (both travel as data, never as
instructions) - no Coach conversation, no other sessions."""

from __future__ import annotations

from typing import Any

from ai_interview.models import InterviewSession
from platform_core.host.context import get_snapshot
from platform_core.security.actor import ActorRef


def candidate_context(session: InterviewSession) -> dict[str, Any]:
    ctx: dict[str, Any] = {"role": session.role, "seniority": session.seniority, "focus": session.focus,
                           "topics": session.topics, "job_description": session.jd_text[:6000],
                           "resume": session.resume_text[:8000],
                           "profile": _background(get_snapshot(ActorRef.user(session.user_id)))}
    return ctx


def _background(profile: dict[str, Any]) -> dict[str, Any]:
    """The profile as background only: the role being interviewed for is the session's, so the profile's own target
    role is left out (models otherwise drift to it)."""
    return {k: v for k, v in profile.items() if k != "target_role"}

