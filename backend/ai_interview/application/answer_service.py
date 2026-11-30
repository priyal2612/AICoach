"""Answers: submit_answer and cancel_turn. The same use cases serve the typed UI, the Coach's in-chat interview and
voice/video interviews (voice_routes.py: the browser sends each spoken answer, transcribed by the API).

Concurrency and retries:
* The session row is locked while an answer is accepted, and only the question now waiting can be answered: an
  answer for any other turn is a stale result (409 stale_turn).
* Each submission carries an idempotency key. Re-sending the same key returns the same result; if the first attempt
  failed half-way (the model was unavailable), the re-send resumes the run from the same checkpoint.
* An answer after the question's deadline (+ a little network grace) is recorded as timed out.
"""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID

from django.db import transaction
from django.utils import timezone

from ai_interview import timing
from ai_interview.application import session_service
from ai_interview.domain import lifecycle, policies
from ai_interview.domain.entities import TurnResult
from ai_interview.models import InterviewSession, Turn
from ai_interview.orchestration import graph_factory
from ai_interview.repositories import current_turn, live_turns, session_for
from platform_core.errors import Conflict, ValidationFailed
from platform_core.observability import metrics
from platform_core.observability.tracing import span
from platform_core.security.actor import ActorRef

S = InterviewSession.Status


def _result(s: InterviewSession, answered: Turn) -> TurnResult:
    s.refresh_from_db()
    answered.refresh_from_db()
    nxt = current_turn(s)
    return TurnResult(session=session_service.view(s), feedback=session_service.feedback_for(s, answered),
                      next_question=session_service.question_view(nxt) if nxt else None,
                      done=s.status in (S.COMPLETING, S.REPORT_GENERATING, S.COMPLETED))


def submit_answer(actor: ActorRef, session_id: UUID | str, turn_id: UUID | str, *, key: str, text: str = "",
                  option: int | None = None) -> TurnResult:
    with transaction.atomic():
        s = session_for(actor, session_id, lock=True)
        turn = s.turns.filter(pk=turn_id).first()
        if turn is None:
            raise Conflict("That question is not part of this interview.", reason="stale_turn")
        if turn.answer_key == key and turn.status != Turn.Status.ASKED:
            if s.status != S.EVALUATING:
                return _result(s, turn)  # the same submission again: its result
            # else the first attempt stopped half-way (the model was unavailable): run it again below
        else:
            if s.status != S.AWAITING_ANSWER or turn.status != Turn.Status.ASKED or current_turn(s) != turn:
                raise Conflict("That question is no longer waiting for an answer.", reason="stale_turn",
                               state=s.status)
            _accept(s, turn, key=key, text=text, option=option)
            lifecycle.transition(s, S.EVALUATING, actor, reason=f"answered {turn.n}")
    started = timezone.now()
    with span("interview.answer", session=str(s.pk), turn=turn.n, mode=s.assessment_mode), \
            timing.collecting() as steps:
        graph_factory.resume(actor, s, turn)
    answer_ms = round((timezone.now() - started).total_seconds() * 1000)
    metrics.observe("interview.turn.latency_ms", answer_ms, mode=s.assessment_mode, channel=s.interaction_channel)
    timing.save(turn.pk, {"llm_evaluate_ms": 0, "llm_question_ms": 0, **steps, "answer_ms": answer_ms})
    return _result(s, turn)


def _accept(s: InterviewSession, turn: Turn, *, key: str, text: str, option: int | None) -> None:
    now = timezone.now()
    late = turn.deadline_at is not None and now > turn.deadline_at + timedelta(seconds=policies.ANSWER_GRACE_S)
    if turn.kind == Turn.Kind.MCQ:
        if option is not None and not 0 <= option < len(turn.options):
            raise ValidationFailed("option is out of range.")
        turn.answer_option = None if late else option
    else:
        if not text.strip():
            raise ValidationFailed("The answer is empty.")
        turn.answer = text.strip()[:8000]
    turn.status = Turn.Status.TIMED_OUT if late or (turn.kind == Turn.Kind.MCQ and option is None) \
        else Turn.Status.ANSWERED
    turn.answered_at, turn.answer_key = now, key[:120]
    turn.save(update_fields=["answer", "answer_option", "status", "answered_at", "answer_key", "updated_at"])


def cancel_turn(actor: ActorRef, session_id: UUID | str, turn_id: UUID | str,
                reason: str = "candidate interrupted") -> TurnResult:
    """Withdraw a question the interviewer generated but the candidate cut off: they had not finished their previous
    answer. The withdrawn question is never asked again; the previous question waits for the full answer, which
    is then submitted again (with a new key) and evaluated from the same checkpoint.

    Allowed only while the withdrawn question is unanswered and is the newest turn. The page stops playing that
    question at the same moment (features/ai-interview/hooks/use-voice-interview.ts)."""
    with transaction.atomic():
        s = session_for(actor, session_id, lock=True)
        turn = s.turns.filter(pk=turn_id).first()
        newest = live_turns(s).order_by("-n").first()
        if turn is None or turn != newest or turn.status != Turn.Status.ASKED or s.status != S.AWAITING_ANSWER:
            raise Conflict("That question can no longer be withdrawn.", reason="stale_turn", state=s.status)
        previous = live_turns(s).filter(n__lt=turn.n).order_by("-n").first()
        if previous is None:
            raise Conflict("The first question can't be withdrawn.", reason="stale_turn")
        turn.status = Turn.Status.CANCELLED
        turn.save(update_fields=["status", "updated_at"])
        previous.status, previous.answer, previous.answer_option = Turn.Status.ASKED, "", None
        previous.score, previous.evaluation, previous.answer_key, previous.answered_at = None, None, "", None
        previous.save(update_fields=["status", "answer", "answer_option", "score", "evaluation", "answer_key",
                                     "answered_at", "updated_at"])
        lifecycle.transition(s, S.AWAITING_ANSWER, actor, reason=f"withdrew {turn.n}: {reason}"[:120],
                             last_activity_at=timezone.now())
    metrics.incr("interview.turn.cancelled", channel=s.interaction_channel)
    return _result(s, previous)
