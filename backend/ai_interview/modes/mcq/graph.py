"""The MCQ assessment: no conversation, no model in the loop (except generating questions when the bank runs short).

    START → select → wait_for_answer → score ─┬─ next ─────→ select …
                                              └─ complete ─→ finish → END
"""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone
from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph

from ai_interview.models import Turn
from ai_interview.modes.mcq import policies, question_selector, scoring
from ai_interview.orchestration import common_nodes as common
from ai_interview.orchestration.state import InterviewState
from ai_interview.repositories import answered_count
from platform_core.graph_runtime.execution_config import actor_of


def select(state: InterviewState, config: RunnableConfig) -> InterviewState:
    session = common.load(state)
    level = state.get("difficulty") or policies.start_level(session)
    asked = list(state.get("asked_refs", []))
    item = question_selector.pick(actor_of(config), session, level, asked)
    out = common.ask(state, config, kind=Turn.Kind.MCQ, question=item.question, options=item.options,
                     topic=item.topic, difficulty=item.difficulty, deadline_s=policies.seconds_for(session, level),
                     question_ref=item)
    return {**out, "difficulty": level, "asked_refs": [*asked, str(item.pk)]}


def score(state: InterviewState, config: RunnableConfig) -> InterviewState:
    session = common.load(state)
    turn = Turn.objects.select_related("question_ref").get(pk=state["turn_id"])
    correct, evaluation = scoring.score(turn)
    with transaction.atomic():
        turn.evaluation, turn.score = evaluation, 100.0 if correct else 0.0
        if turn.status != Turn.Status.TIMED_OUT:
            turn.status = Turn.Status.EVALUATED
        turn.save(update_fields=["evaluation", "score", "status", "updated_at"])
    out_of_time = session.deadline_at is not None and timezone.now() >= session.deadline_at
    done = answered_count(session) >= session.question_limit or out_of_time
    return {"decision": "complete" if done else "next",
            "difficulty": policies.next_level(turn.difficulty or state.get("difficulty", "medium"), correct)}


def after_score(state: InterviewState) -> str:
    return "finish" if state["decision"] == "complete" else "select"


def build() -> StateGraph:
    g = StateGraph(InterviewState)
    g.add_node("select", select)
    g.add_node("wait_for_answer", common.wait_for_answer)
    g.add_node("score", score)
    g.add_node("finish", common.finish)
    g.add_edge(START, "select")
    g.add_edge("select", "wait_for_answer")
    g.add_edge("wait_for_answer", "score")
    g.add_conditional_edges("score", after_score, ["select", "finish"])
    g.add_edge("finish", END)
    return g
