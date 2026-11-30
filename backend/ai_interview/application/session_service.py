"""Interview session use cases. The standalone Interview UI (via the API) and the AI Coach (via
ai_interview.public) call these same functions.

Credits: held when the session is created (idempotent per create key); committed when it completes or is cancelled
after at least one answer (the work was delivered); released when it is cancelled, expires or fails before any
answer.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import datetime, timedelta
from uuid import UUID

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from ai_interview.application import recording_service
from ai_interview.domain import lifecycle, policies
from ai_interview.domain.entities import (
    CreateInterview,
    Feedback,
    InterviewConfig,
    InterviewPreview,
    QuestionView,
    SessionView,
)
from ai_interview.models import Consent, InterviewSession, Report, Turn
from ai_interview.modes.mcq import policies as mcq_policies
from ai_interview.orchestration import graph_factory
from ai_interview.repositories import answered_count, current_turn, session_for
from platform_core.errors import Conflict, KnxtError, ValidationFailed
from platform_core.host import billing
from platform_core.observability import metrics
from platform_core.security.actor import ActorRef, user_id

log = logging.getLogger("ai_interview")
S = InterviewSession.Status


# ---- views ---------------------------------------------------------------------------------------------------------
def question_view(turn: Turn) -> QuestionView:
    return QuestionView(turn_id=turn.pk, n=turn.n, kind=turn.kind, topic=turn.topic,  # type: ignore[arg-type]
                        question=turn.question, spoken_text=turn.spoken_text, options=turn.options,
                        difficulty=turn.difficulty, deadline_at=turn.deadline_at, notice=turn.notice)


def config_of(s: InterviewSession) -> InterviewConfig:
    return InterviewConfig(
        assessment_mode=s.assessment_mode, interaction_channel=s.interaction_channel, purpose=s.purpose,  # type: ignore[arg-type]
        proctoring_enabled=s.proctoring_enabled, recording_enabled=s.recording_enabled,
        interviewer_visual=s.interviewer_visual, role=s.role, seniority=s.seniority,  # type: ignore[arg-type]
        # sessions from before English/Hindi only (te-IN, ta-IN) still open; they show as English
        language=s.language if s.language in ("en-IN", "hi-IN") else "en-IN",  # type: ignore[arg-type]
        focus=s.focus if s.focus in ("technical", "behavioral", "mixed") else "mixed", topics=s.topics,  # type: ignore[arg-type]
        jd_text=s.jd_text, resume_text=s.resume_text, question_limit=s.question_limit,
        custom_questions=s.custom_questions, open_ended=s.open_ended)


def missing_consents(s: InterviewSession) -> list[str]:
    given = set(s.consents.filter(granted=True, withdrawn_at__isnull=True).values_list("kind", flat=True))
    return sorted(policies.required_consents(s) - given)


def view(s: InterviewSession) -> SessionView:
    turn = current_turn(s)
    return SessionView(
        id=s.pk, status=s.status, version=s.version, config=config_of(s), source=s.source, credits=s.credits,
        missing_consents=missing_consents(s), current_question=question_view(turn) if turn else None,
        answered=answered_count(s), question_limit=s.question_limit, started_at=s.started_at,
        deadline_at=s.deadline_at, ended_at=s.ended_at, end_reason=s.end_reason)


def feedback_for(s: InterviewSession, turn: Turn) -> Feedback | None:
    """Per-answer feedback, only when the purpose shows it (practice). Assessments wait for the report."""
    if not policies.visibility(s).feedback_after_each_answer or not turn.evaluation:
        return None
    e = turn.evaluation
    if turn.kind == Turn.Kind.MCQ:
        return Feedback(correct=e.get("correct"), score=turn.score,
                        explanation=e.get("explanation", "") if policies.visibility(s).mcq_explanations else "",
                        summary="Correct." if e.get("correct") else ("Time ran out." if e.get("timed_out")
                                                                       else "Not quite."))
    return Feedback(score=turn.score, summary=e.get("summary", ""), strengths=e.get("strengths", []),
                    gaps=e.get("gaps", []))


# ---- use cases -----------------------------------------------------------------------------------------------------
def preview(actor: ActorRef, c: InterviewConfig) -> InterviewPreview:
    """Validate a configuration and say what it costs and which consents it needs - nothing is created."""
    user_id(actor)
    try:
        policies.validate(c.assessment_mode, c.interaction_channel, c.purpose, c.interviewer_visual,
                          c.proctoring_enabled, c.recording_enabled, c.question_limit)
    except KnxtError as e:
        return InterviewPreview(config=c, available=False, problem=e.detail)
    probe = InterviewSession(recording_enabled=c.recording_enabled, proctoring_enabled=c.proctoring_enabled)
    return InterviewPreview(config=c, available=True, credits=policies.credits_for(c.assessment_mode,
                                                                                   c.interaction_channel),
                            required_consents=sorted(policies.required_consents(probe)),
                            consent_text_version=policies.CONSENT_TEXT_VERSION)


def create(actor: ActorRef, request: CreateInterview) -> SessionView:
    """Validate the configuration, hold credits and create the session. Idempotent per idempotency_key."""
    uid, c = user_id(actor), request.config
    existing = InterviewSession.objects.filter(user_id=uid, idempotency_key=request.idempotency_key).first()
    if existing is not None:
        return view(existing)
    policies.validate(c.assessment_mode, c.interaction_channel, c.purpose, c.interviewer_visual,
                      c.proctoring_enabled, c.recording_enabled, c.question_limit)
    if c.assessment_mode == "mcq" and not c.topics and not c.role.strip():
        raise ValidationFailed("Give the MCQ assessment at least one topic or a role.")
    credits = policies.credits_for(c.assessment_mode, c.interaction_channel)
    hold_id = billing.hold(actor, "interview", credits, key=f"interview:{uid}:{request.idempotency_key}")
    try:
        with transaction.atomic():
            s = InterviewSession.objects.create(
                user_id=uid, assessment_mode=c.assessment_mode, interaction_channel=c.interaction_channel,
                purpose=c.purpose, proctoring_enabled=c.proctoring_enabled, recording_enabled=c.recording_enabled,
                interviewer_visual=c.interviewer_visual, language=c.language, role=c.role.strip(),
                seniority=c.seniority, focus=c.focus, topics=[t.strip() for t in c.topics if t.strip()],
                jd_text=c.jd_text, resume_text=c.resume_text, question_limit=c.question_limit,
                custom_questions=c.custom_questions if c.assessment_mode == "conversational" else [],
                open_ended=c.open_ended and c.assessment_mode == "conversational",
                source=request.source,
                source_ref=request.source_ref, idempotency_key=request.idempotency_key, credits=credits,
                credit_hold_id=hold_id, last_activity_at=timezone.now())
            _grant(s, request.consents)
            if not missing_consents(s):
                lifecycle.transition(s, S.READY, actor, reason="consents complete")
    except IntegrityError:  # the same key, created concurrently
        return view(InterviewSession.objects.get(user_id=uid, idempotency_key=request.idempotency_key))
    metrics.incr("interview.sessions.created", mode=s.assessment_mode, channel=s.interaction_channel,
                 source=s.source)
    return view(s)


def _grant(s: InterviewSession, kinds: Sequence[str]) -> None:
    for kind in kinds:
        Consent.objects.update_or_create(session=s, kind=kind, defaults={
            "granted": True, "text_version": policies.CONSENT_TEXT_VERSION, "withdrawn_at": None})


def record_consents(actor: ActorRef, session_id: UUID | str, granted: list[str]) -> SessionView:
    with transaction.atomic():
        s = session_for(actor, session_id, lock=True)
        if s.status not in (S.CONFIGURED, S.READY):
            raise Conflict("Consents are given before the interview starts.")
        unknown = set(granted) - {"recording", "proctoring", "ai_processing"}
        if unknown:
            raise ValidationFailed(f"unknown consent {', '.join(sorted(unknown))}")
        _grant(s, granted)
        if s.status == S.CONFIGURED and not missing_consents(s):
            lifecycle.transition(s, S.READY, actor, reason="consents complete")
    return view(s)


def start(actor: ActorRef, session_id: UUID | str) -> SessionView:
    """Start the interview and ask the first question. Starting a started interview returns it as it is."""
    with transaction.atomic():
        s = session_for(actor, session_id, lock=True)
        if s.status in lifecycle.RUNNING:
            return view(s)
        if s.status == S.CONFIGURED:
            raise Conflict(f"Consent needed first: {', '.join(missing_consents(s))}.", reason="consent_required")
        now = timezone.now()
        seconds = mcq_policies.session_seconds(s) if s.assessment_mode == "mcq" else None
        lifecycle.transition(s, S.ACTIVE, actor, reason="started", started_at=now,
                             deadline_at=now + timedelta(seconds=seconds) if seconds else None)
    try:
        graph_factory.start(actor, s)
    except Exception:
        log.exception("interview start failed", extra={"session": str(s.pk)})
        s.refresh_from_db()
        if lifecycle.can(s, S.FAILED):
            fail(actor, s, reason="start failed")
        raise
    s.refresh_from_db()
    return view(s)


def pause(actor: ActorRef, session_id: UUID | str) -> SessionView:
    with transaction.atomic():
        s = session_for(actor, session_id, lock=True)
        if s.purpose == InterviewSession.Purpose.ASSESSMENT:
            raise Conflict("Assessments can't be paused.", reason="not_allowed")
        if s.status == S.PAUSED:
            return view(s)
        lifecycle.transition(s, S.PAUSED, actor, reason="paused", status_before_pause=s.status)
    return view(s)


def resume(actor: ActorRef, session_id: UUID | str) -> SessionView:
    """Continue after a pause."""
    with transaction.atomic():
        s = session_for(actor, session_id, lock=True)
        if s.status != S.PAUSED:
            return view(s)
        back = s.status_before_pause or S.AWAITING_ANSWER
        lifecycle.transition(s, back, actor, reason="resumed", status_before_pause="")
    return view(s)


def cancel(actor: ActorRef, session_id: UUID | str, reason: str = "cancelled by candidate") -> SessionView:
    with transaction.atomic():
        s = session_for(actor, session_id, lock=True)
        if s.status in lifecycle.TERMINAL:
            return view(s)
        _settle_credit(actor, s)
        lifecycle.transition(s, S.CANCELLED, actor, reason=reason)
    return view(s)


def end(actor: ActorRef, session_id: UUID | str) -> SessionView:
    """The candidate ends the interview (the only way an open-ended one ends, besides going idle): with at least
    one answer it completes and the report is generated; with none it is cancelled and the credit released."""
    with transaction.atomic():
        s = session_for(actor, session_id, lock=True)
        if s.status in lifecycle.TERMINAL or s.status in (S.COMPLETING, S.REPORT_GENERATING):
            return view(s)
        if s.status == S.EVALUATING:
            raise Conflict("Your last answer is still being evaluated - end the interview in a moment.",
                           reason="evaluating")
        if answered_count(s) == 0:
            _settle_credit(actor, s)
            lifecycle.transition(s, S.CANCELLED, actor, reason="ended by the candidate before answering")
            return view(s)
        s.turns.filter(status=Turn.Status.ASKED).update(status=Turn.Status.SKIPPED)  # the unanswered question
    complete(actor, s, reason="ended by the candidate")
    return view(InterviewSession.objects.get(pk=s.pk))


def complete(actor: ActorRef, s: InterviewSession, reason: str) -> None:
    """No more questions: settle credits and generate the report in the background."""
    from ai_interview import tasks
    from workers.background_worker import enqueue_on_commit

    with transaction.atomic():
        s = InterviewSession.objects.select_for_update().get(pk=s.pk)
        if s.status not in (S.COMPLETING, S.REPORT_GENERATING, S.COMPLETED):
            lifecycle.transition(s, S.COMPLETING, actor, reason=reason)
        _settle_credit(actor, s)
        Report.objects.get_or_create(session=s)
        if s.status == S.COMPLETING:
            lifecycle.transition(s, S.REPORT_GENERATING, actor, reason="report queued")
        enqueue_on_commit(tasks.generate_report, str(s.pk))
        if s.recording_enabled:
            recording_service.close_open(s)
    metrics.incr("interview.sessions.completed", mode=s.assessment_mode)


def fail(actor: ActorRef, s: InterviewSession, reason: str) -> None:
    with transaction.atomic():
        _settle_credit(actor, s)
        lifecycle.transition(s, S.FAILED, actor, reason=reason[:120])


def _settle_credit(actor: ActorRef, s: InterviewSession) -> None:
    if not s.credit_hold_id or s.credit_settled:
        return
    owner = ActorRef.user(s.user_id)
    if answered_count(s) > 0:
        billing.commit(owner, s.credit_hold_id)
        s.credit_settled = "committed"
    else:
        billing.release(owner, s.credit_hold_id)
        s.credit_settled = "released"
    InterviewSession.objects.filter(pk=s.pk).update(credit_settled=s.credit_settled)


def expire_stale(now: datetime | None = None) -> int:
    """The sweeper (background schedule): sessions never started, idle (including a closed tab), or past their
    deadline. Sessions with answers complete with a report; those without expire and their credit is released."""
    now = now or timezone.now()
    system = ActorRef.system("background")
    count = 0
    ready_cutoff = now - timedelta(minutes=settings.AI_INTERVIEW_READY_TTL_MIN)
    idle_cutoff = now - timedelta(minutes=settings.AI_INTERVIEW_IDLE_TIMEOUT_MIN)
    candidates = InterviewSession.objects.filter(status__in=list(lifecycle.OPEN - {S.COMPLETING, S.REPORT_GENERATING}))
    for s in candidates:
        last = s.last_activity_at or s.created_at
        reason = ""
        if s.status in (S.CONFIGURED, S.READY) and last < ready_cutoff:
            reason = "not started in time"
        elif s.deadline_at and now >= s.deadline_at and s.status in lifecycle.RUNNING:
            reason = "time limit reached"
        elif s.status in lifecycle.RUNNING | {S.PAUSED} and last < idle_cutoff:
            reason = "idle"
        if not reason:
            continue
        if answered_count(s) > 0 and lifecycle.can(s, S.COMPLETING):
            complete(system, s, reason=reason)
        else:
            with transaction.atomic():
                _settle_credit(system, s)
                lifecycle.transition(s, S.EXPIRED, system, reason=reason)
        count += 1
    return count
