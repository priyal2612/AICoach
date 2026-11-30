"""Proctoring runs only for assessments configured with it AND the candidate's explicit consent (given before the
interview starts and never withdrawn)."""

from __future__ import annotations

from ai_interview.models import Consent, InterviewSession


def active(session: InterviewSession) -> bool:
    return session.proctoring_enabled and Consent.objects.filter(
        session=session, kind=Consent.Kind.PROCTORING, granted=True, withdrawn_at__isnull=True).exists()
