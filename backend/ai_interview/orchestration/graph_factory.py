"""Picks the graph for a session's assessment mode and runs it with a durable checkpoint per session.

    start(actor, session)          first run: plans/selects and asks the first question, then waits
    resume(actor, session, turn)   continues from where that turn's question waited (turn.resume_checkpoint_id),
                                   so a cancelled turn (cancel_turn) re-runs from the right point
    recover(actor, session)        rebuilds the run from the session's rows when its checkpoint is missing or
                                   behind (rows are the source of truth; see docs/architecture/03-interview.md)

The thread id is the session id. After each run, the checkpoint where the graph waits is stored on the waiting turn.
"""

from __future__ import annotations

from functools import cache
from typing import Any

from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command

from ai_interview.models import InterviewSession, Turn
from ai_interview.modes.conversational import graph as conversational
from ai_interview.modes.mcq import graph as mcq
from ai_interview.orchestration.state import InterviewState
from ai_interview.repositories import current_turn, live_turns
from platform_core.graph_runtime.checkpointing import deferred_writes, saver
from platform_core.graph_runtime.execution_config import run_config
from platform_core.observability.tracing import span
from platform_core.security.actor import ActorRef

BUILDERS = {InterviewSession.Mode.CONVERSATIONAL: conversational.build, InterviewSession.Mode.MCQ: mcq.build}
ASK_NODE = {InterviewSession.Mode.CONVERSATIONAL: "ask", InterviewSession.Mode.MCQ: "select"}


@cache
def graph_for(mode: str) -> CompiledStateGraph:
    return BUILDERS[mode]().compile(checkpointer=saver(), name=f"interview_{mode}")  # type: ignore[index]


def _config(actor: ActorRef, session: InterviewSession, checkpoint_id: str = "") -> Any:
    cfg = run_config(actor, thread_id=str(session.pk), graph=f"interview_{session.assessment_mode}")
    if checkpoint_id:
        cfg["configurable"]["checkpoint_id"] = checkpoint_id
    return cfg


def _remember_wait(actor: ActorRef, session: InterviewSession) -> None:
    """Store, on the question now waiting, the checkpoint the graph waits at."""
    session.refresh_from_db()
    turn = current_turn(session)
    if turn is None or turn.resume_checkpoint_id:
        return
    snapshot = graph_for(session.assessment_mode).get_state(_config(actor, session))
    turn.resume_checkpoint_id = snapshot.config["configurable"]["checkpoint_id"]
    turn.save(update_fields=["resume_checkpoint_id", "updated_at"])


def start(actor: ActorRef, session: InterviewSession) -> None:
    initial: InterviewState = {"session_id": str(session.pk), "topic_index": 0, "follow_ups": 0, "asked_refs": []}
    with (span("interview.graph.start", session=str(session.pk), mode=session.assessment_mode),
          deferred_writes(str(session.pk))):
        graph_for(session.assessment_mode).invoke(initial, _config(actor, session))
    _remember_wait(actor, session)


def resume(actor: ActorRef, session: InterviewSession, turn: Turn) -> None:
    if not turn.resume_checkpoint_id or saver().get_tuple(_config(actor, session, turn.resume_checkpoint_id)) is None:
        recover(actor, session, turn)
        turn.refresh_from_db()
    with span("interview.graph.resume", session=str(session.pk), turn=turn.n), deferred_writes(str(session.pk)):
        graph_for(session.assessment_mode).invoke(Command(resume={"turn_id": str(turn.pk)}),
                                                  _config(actor, session, turn.resume_checkpoint_id))
    _remember_wait(actor, session)


def recover(actor: ActorRef, session: InterviewSession, turn: Turn) -> None:
    """Re-create the waiting point for `turn` from the rows (the checkpoint was lost or is older than the rows)."""
    turns = list(live_turns(session).order_by("n"))
    main = [t for t in turns if t.kind == Turn.Kind.QUESTION]
    state: InterviewState = {
        "session_id": str(session.pk), "turn_id": str(turn.pk),
        "topic_index": max(0, len(main) - 1),
        "follow_ups": sum(1 for t in turns if t.kind == Turn.Kind.FOLLOW_UP and main and t.n > main[-1].n),
        "difficulty": turn.difficulty or "medium",
        "asked_refs": [str(t.question_ref_id) for t in turns if t.question_ref_id],
    }
    graph = graph_for(session.assessment_mode)
    saver().delete_thread(str(session.pk))
    cfg = graph.update_state(_config(actor, session), state, as_node=ASK_NODE[session.assessment_mode])  # type: ignore[index]
    turn.resume_checkpoint_id = cfg["configurable"]["checkpoint_id"]
    turn.save(update_fields=["resume_checkpoint_id", "updated_at"])
