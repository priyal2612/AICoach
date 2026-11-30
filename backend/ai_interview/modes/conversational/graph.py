"""The conversational interview (text, voice and video share it; video only adds the candidate's camera).

    The plan is the planned topics, then any questions added at setup (asked word for word, no model call).

    START → plan → ask → wait_for_answer → evaluate ─┬─ follow_up ─→ ask_follow_up → wait_for_answer …
                    ↑                                 ├─ next ──────→ advance → ask …
                    │                                 └─ complete ──→ finish → END
                                                      └─ redirect ──→ (warn, same question) → wait_for_answer …
    (model calls: plan, ask, evaluate - the decision after evaluate is code: followup_selector.choose; an off-topic
    answer goes to redirect; open-ended interviews never reach finish - advance plans more topics instead)
"""

from __future__ import annotations

from django.db import transaction
from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph

from ai_interview import timing
from ai_interview.models import Turn
from ai_interview.modes.conversational import answer_evaluator, followup_selector, planner, question_generator
from ai_interview.orchestration import common_nodes as common
from ai_interview.orchestration.state import InterviewState
from ai_interview.repositories import live_turns
from platform_core.graph_runtime.execution_config import actor_of
from platform_core.observability.tracing import span


def plan(state: InterviewState, config: RunnableConfig) -> InterviewState:
    """Start at once: a fixed introduction first; the topics are planned in the background (planner.fill)."""
    from ai_interview import tasks
    from workers.background_worker import enqueue_on_commit

    session = common.load(state)
    if not session.plan:
        session.plan = planner.opening(session)
        session.save(update_fields=["plan", "updated_at"])
        enqueue_on_commit(tasks.plan_interview, str(session.pk))
    return {"topic_index": 0, "follow_ups": 0}


def ask(state: InterviewState, config: RunnableConfig) -> InterviewState:
    session = common.load(state)
    topic = session.plan[state["topic_index"]]
    if topic.get("kind") == "warmup":  # the opening: fixed, no model call, so Start is instant
        question, spoken = planner.warmup_question(session)
        return common.ask(state, config, kind=Turn.Kind.QUESTION, question=question, topic=topic["title"],
                          spoken_text=spoken)
    if topic.get("kind") == "custom":  # added at setup: asked word for word, no model call
        reaction = (state.get("reaction") or "").strip()
        intro = "I also have a question I was asked to include."
        lead = f"{reaction} {intro}".strip()
        if any(t.get("kind") == "custom" for t in session.plan[: state["topic_index"]]):
            lead = reaction or "Here's another one."
        return common.ask(state, config, kind=Turn.Kind.QUESTION, question=topic["question"], topic=topic["title"],
                          spoken_text=f"{lead} {topic['question']}".strip())
    last = live_turns(session).exclude(status=Turn.Status.ASKED).order_by("-n").first()
    with span("interview.question", session=state["session_id"]), timing.step("llm_question_ms"):
        out = question_generator.next_question(actor_of(config), session, topic, last)
    # after an answer the evaluator's reaction (it heard the answer) leads; the question's own is only the opening
    reaction = (state.get("reaction") or out.reaction or "").strip()
    if reaction and reaction in out.question:  # the model already opened with it: say it once
        reaction = ""
    return common.ask(state, config, kind=Turn.Kind.QUESTION, question=out.question, topic=topic["title"],
                      spoken_text=f"{reaction} {out.question}".strip())


def ask_follow_up(state: InterviewState, config: RunnableConfig) -> InterviewState:
    session = common.load(state)
    topic = session.plan[state["topic_index"]]
    question, reaction = state["follow_up_question"], state.get("reaction", "")
    out = common.ask(state, config, kind=Turn.Kind.FOLLOW_UP, question=question, topic=topic["title"],
                     spoken_text=f"{reaction} {question}".strip())
    return {**out, "follow_ups": state.get("follow_ups", 0) + 1}


def evaluate(state: InterviewState, config: RunnableConfig) -> InterviewState:
    session = common.load(state)
    turn = Turn.objects.get(pk=state["turn_id"])
    with span("interview.evaluate", session=state["session_id"], turn=turn.n), timing.step("llm_evaluate_ms"):
        result = answer_evaluator.evaluate(actor_of(config), session, turn, state.get("follow_ups", 0))
    with transaction.atomic():
        turn.score, turn.evaluation, turn.status = result.score, result.model_dump(), Turn.Status.EVALUATED
        turn.save(update_fields=["score", "evaluation", "status", "updated_at"])
    if result.relevance == "off_topic":  # the guardrail: warn, then the same question again
        return {"decision": "redirect", "warnings": state.get("warnings", 0) + 1, "reaction": "",
                "redirect_reason": "off_topic"}
    if result.relevance == "background":  # other voices, not the candidate: ask for quiet, no warning count
        return {"decision": "redirect", "reaction": "", "redirect_reason": "background"}
    decision, skip_planned = followup_selector.choose(session, result, state["topic_index"],
                                                      state.get("follow_ups", 0))
    return {"decision": decision, "follow_up_question": result.follow_up_question, "reaction": result.reaction,
            "skip_planned": state.get("skip_planned", False) or skip_planned}


BACKGROUND = ("It sounds like there are other voices around you. Please move somewhere quiet, then answer the "
              "question when you're ready.")
WARNINGS = [
    "Please focus on the interview rather than joking around - let's keep this serious.",
    "I need you to take this seriously. Please answer the question properly.",
    "That's off topic again. Please stay focused on the interview - this is noted in your report.",
]


def redirect(state: InterviewState, config: RunnableConfig) -> InterviewState:
    """Guardrail: the last answer was off topic (jokes, unrelated talk). Warn - more firmly each time - and ask the
    same question again. Only the candidate ends the interview; the warnings are part of the record."""
    session = common.load(state)
    turn = Turn.objects.get(pk=state["turn_id"])
    warning = (BACKGROUND if state.get("redirect_reason") == "background"
               else WARNINGS[min(state.get("warnings", 1), len(WARNINGS)) - 1])
    topic = session.plan[state["topic_index"]]
    return common.ask(state, config, kind=Turn.Kind.FOLLOW_UP, question=turn.question, topic=topic["title"],
                      spoken_text=f"{warning} Let me ask again: {turn.question}", notice=warning)


def advance(state: InterviewState, config: RunnableConfig) -> InterviewState:
    session = common.load(state)
    nxt = followup_selector.next_index(session, state["topic_index"], state.get("skip_planned", False))
    if nxt is not None and session.plan[nxt] == planner.PENDING:  # answered before the background plan finished
        with span("interview.plan", session=state["session_id"]), timing.step("llm_plan_ms"):
            planner.fill(actor_of(config), state["session_id"])
        session = common.load(state)
        nxt = followup_selector.next_index(session, state["topic_index"], state.get("skip_planned", False))
    if nxt is None and session.open_ended:  # out of topics, but only the candidate ends it: plan more
        with span("interview.plan_more", session=state["session_id"]):
            fresh = planner.more(actor_of(config), session)
        nxt = len(session.plan)
        session.plan = [*session.plan, *fresh]
        session.save(update_fields=["plan", "updated_at"])
    return {"topic_index": nxt if nxt is not None else state["topic_index"] + 1, "follow_ups": 0}


def after_evaluate(state: InterviewState) -> str:
    return {"follow_up": "ask_follow_up", "next": "advance", "complete": "finish",
            "redirect": "redirect"}[state["decision"]]


def build() -> StateGraph:
    g = StateGraph(InterviewState)
    g.add_node("plan", plan)
    g.add_node("ask", ask)
    g.add_node("ask_follow_up", ask_follow_up)
    g.add_node("wait_for_answer", common.wait_for_answer)
    g.add_node("evaluate", evaluate)
    g.add_node("advance", advance)
    g.add_node("redirect", redirect)
    g.add_node("finish", common.finish)
    g.add_edge(START, "plan")
    g.add_edge("plan", "ask")
    g.add_edge("ask", "wait_for_answer")
    g.add_edge("ask_follow_up", "wait_for_answer")
    g.add_edge("wait_for_answer", "evaluate")
    g.add_conditional_edges("evaluate", after_evaluate, ["ask_follow_up", "advance", "finish", "redirect"])
    g.add_edge("redirect", "wait_for_answer")
    g.add_edge("advance", "ask")
    g.add_edge("finish", END)
    return g
