"""The Coach graph, one run per candidate message (thread "coach:<conversation>:<message>").

    START → route ─┬─ clarify ───────────────────────────────────────────────→ END (the question is the reply)
                   ├─ parallel ─→ run_parallel_step x N (Send) ──────────────→ END
                   └─ single / sequential ─→ next ─┬─ run_step ─→ next …
                                                   ├─ propose_launch ─┬─ await_confirmation ⏸ ─→ launch ─→ next …
                                                   │                  └─ (no confirmation needed) ─→ next …
                                                   └─ END
    The reply is assembled from the results afterwards (output_assembler.py), also at the ⏸ pause.
"""

from __future__ import annotations

from functools import cache
from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Send

from ai_coach.orchestration import nodes
from ai_coach.orchestration.state import CoachState
from platform_core.graph_runtime.checkpointing import saver


def after_route(state: CoachState) -> Any:
    plan = state["plan"]
    if plan["mode"] == "clarify":
        return END
    if plan["mode"] == "parallel":
        return [Send("run_parallel_step", {**state, "step": s}) for s in plan["steps"]]
    return next_step(state)


def next_step(state: CoachState) -> str:
    steps, cursor = state["plan"]["steps"], state.get("cursor", 0)
    if cursor >= len(steps):
        return END
    return "propose_launch" if steps[cursor]["capability"] == "interview_launch" else "run_step"


def after_proposal(state: CoachState) -> str:
    last = state["results"][-1]
    return "await_confirmation" if last.get("status") == "awaiting_confirmation" else next_step(state)


def build() -> StateGraph:
    g = StateGraph(CoachState)
    g.add_node("route", nodes.route)
    g.add_node("run_step", nodes.run_step)
    g.add_node("run_parallel_step", nodes.run_parallel_step)  # type: ignore[type-var]
    g.add_node("propose_launch", nodes.propose_launch)
    g.add_node("await_confirmation", nodes.await_confirmation)
    g.add_node("launch", nodes.launch)
    g.add_edge(START, "route")
    g.add_conditional_edges("route", after_route, ["run_parallel_step", "run_step", "propose_launch", END])
    g.add_conditional_edges("run_step", next_step, ["run_step", "propose_launch", END])
    g.add_edge("run_parallel_step", END)
    g.add_conditional_edges("propose_launch", after_proposal, ["await_confirmation", "run_step", "propose_launch",
                                                               END])
    g.add_edge("await_confirmation", "launch")
    g.add_conditional_edges("launch", next_step, ["run_step", "propose_launch", END])
    return g


@cache
def graph() -> CompiledStateGraph:
    return build().compile(checkpointer=saver(), name="coach")
