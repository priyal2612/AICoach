"""Reports: generated once per session in the background, then the session completes and interview.completed is
published - in one transaction, so the event is sent exactly when the report exists."""

from __future__ import annotations

import logging
from uuid import UUID

from django.db import transaction

from ai_interview.application import archive_service
from ai_interview.domain import events, lifecycle
from ai_interview.domain.entities import ReportSummary, ReportView
from ai_interview.evaluation import report_generator
from ai_interview.models import InterviewSession, Report
from ai_interview.proctoring import activity
from ai_interview.repositories import session_for
from platform_core.errors import NotFound
from platform_core.observability.tracing import span
from platform_core.security.actor import ActorRef

log = logging.getLogger("ai_interview")
S = InterviewSession.Status


def generate(session_id: str) -> None:
    system = ActorRef.system("background")
    session = InterviewSession.objects.get(pk=session_id)
    if session.status != S.REPORT_GENERATING:
        return  # already done, or not ready: safe to run twice
    owner = ActorRef.user(session.user_id)
    try:
        with span("interview.report", session=session_id, mode=session.assessment_mode):
            data = report_generator.build(owner, session)
    except Exception as exc:
        log.exception("report failed", extra={"session": session_id})
        with transaction.atomic():
            Report.objects.filter(session=session).update(status=Report.Status.FAILED, error=str(exc)[:200])
            lifecycle.transition(session, S.FAILED, system, reason="report failed")
        return
    with transaction.atomic():
        Report.objects.update_or_create(session=session, defaults={**data, "status": Report.Status.READY,
                                                                   "error": ""})
        lifecycle.transition(session, S.COMPLETED, system, reason="report ready")
        events.interview_completed(session, data.get("overall"))
        # its files (transcript, report, proctoring report) go to GCS once this is committed
        transaction.on_commit(lambda: archive_service.archive(session_id))


def retry(session_id: str) -> None:
    """Operator action (runbook): generate a failed report again."""
    session = InterviewSession.objects.get(pk=session_id)
    if session.status == S.FAILED and Report.objects.filter(session=session).exists():
        lifecycle.transition(session, S.REPORT_GENERATING, ActorRef.system("operator"), reason="report retried")
        generate(session_id)


def get(actor: ActorRef, session_id: UUID | str) -> ReportView:
    session = session_for(actor, session_id)
    report = Report.objects.filter(session=session).first()
    if report is None:
        raise NotFound("There is no report for this interview yet.")
    return ReportView(session_id=session.pk, status=report.status, overall=report.overall,  # type: ignore[arg-type]
                      dimensions=report.dimensions, strengths=report.strengths, improvements=report.improvements,
                      practice_topics=report.practice_topics, summary=report.summary,
                      per_question=report.per_question, rubric_version=report.rubric_version,
                      readiness=report.readiness, confidence=report.confidence,
                      recommendation=report.recommendation, jd_coverage=report.jd_coverage, checks=report.checks,
                      proctoring=activity.summary(session))


def summary(actor: ActorRef, session_id: UUID | str) -> ReportSummary | None:
    """The limited view for other modules: no transcript, recordings or proctoring data."""
    session = session_for(actor, session_id)
    report = Report.objects.filter(session=session, status=Report.Status.READY).first()
    if report is None:
        return None
    return ReportSummary(session_id=session.pk, role=session.role, assessment_mode=session.assessment_mode,
                         purpose=session.purpose, overall=report.overall, strengths=report.strengths[:3],
                         improvements=report.improvements[:3], practice_topics=report.practice_topics[:4],
                         completed_at=session.ended_at)
