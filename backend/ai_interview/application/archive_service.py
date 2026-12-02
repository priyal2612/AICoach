"""A finished interview's files in GCS, written once its report is ready (report_service.generate):

    transcript/<user>/practice_<role>_transcript_<date>_<ref>.txt    every question and answer, in order
    report/<user>/practice_<role>_report_<date>_<ref>.json           the report as the candidate sees it
    proctoring/<user>/practice_<role>_proctoring_<date>_<ref>.pdf    proctored interviews only: the recruiter report
                                                                     as it stood at completion (reviews change the
                                                                     live one, which is still built on request)

The database stays the source of truth; these files are its archive. A failed upload is logged and retried with
the report retry runbook; it never fails the interview. Erasure deletes them (erasers.py).
"""

from __future__ import annotations

import json
import logging
from typing import Any

from django.utils import timezone

from ai_interview.models import InterviewSession, Report, Turn
from ai_interview.proctoring import activity, recruiter_report
from ai_interview.storage_names import session_key
from platform_core.storage import object_store

log = logging.getLogger("ai_interview")
SKIP = {Turn.Status.CANCELLED}


def transcript_text(session: InterviewSession) -> str:
    start = session.started_at or session.created_at
    lines = [f"Interview transcript - {session.role} ({session.assessment_mode}, {session.interaction_channel})",
             f"Started {timezone.localtime(start).isoformat(timespec='seconds')}", ""]
    for t in session.turns.exclude(status__in=SKIP).order_by("n"):
        at = int(max(0, (t.asked_at - start).total_seconds())) if t.asked_at and start else 0
        lines.append(f"[{at // 60:02d}:{at % 60:02d}] Interviewer: {t.spoken_text or t.question}")
        if t.kind == Turn.Kind.MCQ and t.answer_option is not None and 0 <= t.answer_option < len(t.options):
            answer = f"(option {t.answer_option + 1}) {t.options[t.answer_option]}"
        else:
            answer = t.answer or f"({t.get_status_display().lower()})"
        lines.append(f"        Candidate: {answer}")
    return "\n".join(lines) + "\n"


def report_json(session: InterviewSession, report: Report) -> dict[str, Any]:
    return {
        "session_id": str(session.pk), "role": session.role, "seniority": session.seniority,
        "assessment_mode": session.assessment_mode, "channel": session.interaction_channel, "purpose": session.purpose,
        "started_at": session.started_at.isoformat() if session.started_at else None,
        "ended_at": session.ended_at.isoformat() if session.ended_at else None,
        "overall": report.overall, "readiness": report.readiness, "confidence": report.confidence,
        "summary": report.summary, "dimensions": report.dimensions, "strengths": report.strengths,
        "improvements": report.improvements, "practice_topics": report.practice_topics,
        "recommendation": report.recommendation, "jd_coverage": report.jd_coverage,
        "per_question": report.per_question, "rubric_version": report.rubric_version,
        "proctoring": activity.summary(session),
    }


def archive(session_id: str) -> list[str]:
    """Write the files; returns the keys written. Safe to run again (same names, overwritten)."""
    session = InterviewSession.objects.get(pk=session_id)
    report = Report.objects.filter(session=session, status=Report.Status.READY).first()
    written: list[str] = []
    jobs: list[tuple[str, str, Any, str]] = [
        ("transcript", "txt", lambda: transcript_text(session).encode(), "text/plain; charset=utf-8"),
    ]
    if report is not None:
        jobs.append(("report", "json", lambda: json.dumps(report_json(session, report), indent=2, default=str).encode(),
                     "application/json"))
    if session.proctoring_enabled:
        jobs.append(("proctoring", "pdf", lambda: recruiter_report.build(session), "application/pdf"))
    for kind, ext, make, content_type in jobs:
        key = session_key(session, kind, ext)
        try:
            object_store.write_bytes(key, make(), content_type)
            written.append(key)
        except Exception:
            log.exception("archive upload failed", extra={"session": str(session.pk), "kind": kind})
    return written
