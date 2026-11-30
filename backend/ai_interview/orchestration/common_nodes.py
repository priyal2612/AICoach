"""Nodes every interview mode uses. All of them are deterministic: they save to the session's rows and move the
lifecycle (domain/lifecycle.py), so persistence never depends on a model remembering to call a save tool.

    wait_for_answer   stops the run at interrupt() until submit_answer resumes it with {"turn_id": ...}
    finish            no more questions: completing, settle credits, queue the report
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from django.db import transaction
from django.utils import timezone
from langchain_core.runnables import RunnableConfig
from langgraph.types import interrupt

from ai_interview.domain import lifecycle
from ai_interview.models import InterviewSession, Turn
from ai_interview.orchestration.state import InterviewState
from ai_interview.repositories import next_number
from platform_core.errors import Conflict
from platform_core.graph_runtime.execution_config import actor_of

S = InterviewSession.Status


def load(state: InterviewState) -> InterviewSession:
    return InterviewSession.objects.get(pk=state["session_id"])


def ask(state: InterviewState, config: RunnableConfig, *, kind: str, question: str, spoken_text: str = "",
        topic: str = "", options: list[str] | None = None, difficulty: str = "", deadline_s: int | None = None,
        question_ref: Any = None, notice: str = "") -> InterviewState:
    """Save a new question and wait for its answer (active/evaluating -> awaiting_answer)."""
    session = load(state)
    with transaction.atomic():
        turn = Turn.objects.create(
            session=session, n=next_number(session), kind=kind, question=question, spoken_text=spoken_text or question,
            topic=topic[:120], options=options or [], difficulty=difficulty, question_ref=question_ref,
            notice=notice[:300],
            deadline_at=timezone.now() + timedelta(seconds=deadline_s) if deadline_s else None)
        lifecycle.transition(session, S.AWAITING_ANSWER, actor_of(config), reason=f"asked {turn.n}")
    return {"turn_id": str(turn.pk)}


def wait_for_answer(state: InterviewState) -> InterviewState:
    """Pause the run here. The answer itself is saved by answer_service before the run resumes; the resume value
    only names the turn it answers, so a stale resume (another turn) is rejected."""
    resumed = interrupt({"waiting_for": state["turn_id"]})
    if str(resumed.get("turn_id")) != state["turn_id"]:
        raise Conflict("That answer is for a different question.", reason="stale_turn")
    return {}


def finish(state: InterviewState, config: RunnableConfig) -> InterviewState:
    from ai_interview.application import session_service

    session_service.complete(actor_of(config), load(state), reason="all questions asked")
    return {}
