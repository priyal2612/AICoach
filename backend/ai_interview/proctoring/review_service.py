"""Human review of proctoring flags. Reviewers (staff here; an org capability in knxt) see the flag, its rule and
the raw events - never a computed verdict - and record a decision with a note. Every view and decision is audited.
Candidates see their own flags and how they were resolved."""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from uuid import UUID

from django.conf import settings
from django.utils import timezone

from ai_interview.models import InterviewSession, ProctoringEvent, ReviewFlag
from ai_interview.repositories import session_for
from platform_core.errors import NotFound
from platform_core.security import audit
from platform_core.security.actor import ActorRef


def flag_dict(f: ReviewFlag, with_events: bool = False) -> dict[str, Any]:
    d: dict[str, Any] = {"id": str(f.pk), "session_id": str(f.session_id), "rule": f.rule, "severity": f.severity,
                         "summary": f.summary, "status": f.status, "review_note": f.review_note,
                         "reviewed_at": f.reviewed_at, "created_at": f.created_at}
    if with_events:
        d["events"] = [{"kind": e.kind, "at": e.at, "duration_ms": e.duration_ms}
                       for e in ProctoringEvent.objects.filter(pk__in=f.evidence).order_by("at")]
    return d


def queue(reviewer: ActorRef) -> list[dict[str, Any]]:
    flags = list(ReviewFlag.objects.filter(status=ReviewFlag.Status.OPEN).order_by("created_at")[:100])
    audit.record(reviewer, "review_flags", "ai_interview.review_queue", reason=f"{len(flags)} open flags")
    return [flag_dict(f, with_events=True) for f in flags]


def review(reviewer: ActorRef, flag_id: UUID | str, decision: str, note: str) -> dict[str, Any]:
    flag = ReviewFlag.objects.filter(pk=flag_id).first()
    if flag is None:
        raise NotFound()
    flag.status, flag.review_note = decision, note
    flag.reviewer_id, flag.reviewed_at = reviewer.id, timezone.now()
    flag.save(update_fields=["status", "review_note", "reviewer_id", "reviewed_at", "updated_at"])
    audit.record(reviewer, "review_decision", f"ai_interview.review_flag:{flag.pk}", reason=decision)
    return flag_dict(flag)


def proctored_sessions(reviewer: ActorRef) -> list[dict[str, Any]]:
    """The most recent proctored interviews, for recruiters to open their reports."""
    sessions = (InterviewSession.objects.filter(proctoring_enabled=True).exclude(started_at=None)
                .select_related("user").order_by("-started_at")[:100])
    audit.record(reviewer, "review_sessions", "ai_interview.proctored_sessions", reason=f"{len(sessions)} sessions")
    out = []
    for s in sessions:
        flags = list(s.review_flags.values_list("status", flat=True))
        out.append({"id": str(s.pk), "candidate": s.user.get_username(), "role": s.role, "purpose": s.purpose,
                    "channel": s.interaction_channel, "status": s.status, "started_at": s.started_at,
                    "ended_at": s.ended_at, "signals": s.proctoring_events.count(), "flags": len(flags),
                    "open_flags": flags.count(ReviewFlag.Status.OPEN)})
    return out


def recruiter_pdf(reviewer: ActorRef, session_id: UUID | str) -> tuple[bytes, str]:
    from ai_interview.proctoring import recruiter_report

    session = InterviewSession.objects.filter(pk=session_id, proctoring_enabled=True).select_related("user").first()
    if session is None:
        raise NotFound()
    audit.record(reviewer, "proctoring_report", f"ai_interview.session:{session.pk}", reason="recruiter download")
    return recruiter_report.build(session), recruiter_report.filename(session)


def for_candidate(actor: ActorRef, session_id: UUID | str) -> list[dict[str, Any]]:
    session = session_for(actor, session_id)
    return [flag_dict(f) for f in session.review_flags.all()]


def delete_expired() -> int:
    cutoff = timezone.now() - timedelta(days=settings.AI_INTERVIEW_RETENTION_DAYS["proctoring"])
    events, _ = ProctoringEvent.objects.filter(created_at__lt=cutoff).delete()
    flags, _ = ReviewFlag.objects.filter(created_at__lt=cutoff).delete()
    if events or flags:
        audit.record(ActorRef.system("retention"), "delete", "ai_interview.proctoring",
                     reason=f"{events} events, {flags} flags past retention")
    return events + flags
