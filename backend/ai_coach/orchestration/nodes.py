"""The Coach graph's nodes. Only `route` and the guidance capability are model decisions; everything else -
validation, ordering, context, launching and assembling - is deterministic code.

    route              the router model proposes a plan; router.validate() decides what runs
    run_step           sequential: runs plan.steps[cursor] with its minimal context and the results it depends on
    run_parallel_step  one independent step (fanned out with Send)
    propose_launch     interview_launch: configuration, credits, consents -> a confirmation card
    await_confirmation interrupt(): the run stops until the candidate confirms or declines
    launch             creates the session through the interview client (or records the decline)
"""

from __future__ import annotations

import datetime as dt
import logging
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.types import interrupt
from pydantic import ValidationError

from ai_coach import prompts
from ai_coach.application import context as ctx
from ai_coach.application import interview_launcher
from ai_coach.capabilities.artifacts import service as artifacts
from ai_coach.capabilities.drills import service as drills
from ai_coach.capabilities.guidance import agent as guidance
from ai_coach.capabilities.interview_qna import service as interview_qna
from ai_coach.capabilities.outreach import service as outreach
from ai_coach.capabilities.plan import service as plan
from ai_coach.capabilities.resume_builder import service as resume_builder
from ai_coach.capabilities.resume_checker import service as resume_checker
from ai_coach.capabilities.roadmap import service as roadmap
from ai_coach.capabilities.skill_gaps import service as skill_gaps
from ai_coach.domain.entities import CapabilityResult
from ai_coach.models import Conversation, Message
from ai_coach.orchestration import router
from ai_coach.orchestration.state import CoachState
from platform_core.errors import KnxtError
from platform_core.graph_runtime.execution_config import actor_of
from platform_core.llm import gateway as ai
from platform_core.observability import metrics
from platform_core.observability.tracing import span

log = logging.getLogger("ai_coach")
RUNNERS = {"guidance": guidance.run, "roadmap": roadmap.run, "interview_qna": interview_qna.run,
           "resume_checker": resume_checker.run, "resume_builder": resume_builder.run, "skill_gaps": skill_gaps.run,
           "artifact": artifacts.run, "outreach": outreach.run, "drill": drills.run, "plan_update": plan.run}


def _conversation(state: CoachState) -> Conversation:
    return Conversation.objects.get(pk=state["conversation_id"])


def route(state: CoachState, config: RunnableConfig) -> CoachState:
    actor = actor_of(config)
    c = ctx.build(actor, "router", conversation=_conversation(state), message=state["message"],
                  message_id=state["message_id"])
    with span("coach.route", conversation=state["conversation_id"]) as fields:
        proposed = ai.generate(actor, prompts.ROUTE, {"candidate_message": state["message"], "profile": c["profile"],
                                                      "conversation": c["conversation"],
                                                      "today": dt.date.today().isoformat()}, router.RoutePlan)
        plan = router.validate(proposed)
        fields.update(mode=plan["mode"], steps=",".join(s["capability"] for s in plan["steps"]))
    metrics.incr(f"coach.route.{plan['mode']}")
    return {"plan": plan, "cursor": 0, "shown": 0}


def _prior(state: CoachState) -> dict[str, dict[str, Any]]:
    return {r["capability"]: r.get("data", {}) for r in state.get("results", []) if r.get("status") == "done"}


def _run(state: CoachState, config: RunnableConfig, step: dict[str, Any]) -> dict[str, Any]:
    """One capability with its own minimal context. Its failures become a result the reply explains."""
    actor, capability = actor_of(config), step["capability"]
    context = ctx.build(actor, capability, conversation=_conversation(state), message=state["message"],
                        message_id=state["message_id"], prior=_prior(state))
    args = {**step.get("args", {}), "instruction": step.get("instruction", "")} if capability == "guidance" \
        else step.get("args", {})
    try:
        with span(f"coach.capability.{capability}", conversation=state["conversation_id"]):
            result = RUNNERS[capability](actor, args, context)
    except KnxtError as e:
        result = CapabilityResult(capability=capability, status="error", text=f"I couldn't do that: {e.detail}")
    except ai.AIError as e:
        result = CapabilityResult(capability=capability, status="error",
                                  text=f"The {capability.replace('_', ' ')} step is unavailable right now ({e.code}); "
                                       "please try again in a moment.")
    except ValidationError:  # the router's arguments didn't fit the capability: say so instead of a server error
        log.warning("capability arguments invalid", extra={"capability": capability}, exc_info=True)
        result = CapabilityResult(capability=capability, status="error",
                                  text="I couldn't quite work out the details for that - could you say it another way?")
    return result.model_dump(mode="json")


def run_step(state: CoachState, config: RunnableConfig) -> CoachState:
    step = state["plan"]["steps"][state["cursor"]]
    return {"results": [_run(state, config, step)], "cursor": state["cursor"] + 1}


def run_parallel_step(state: dict[str, Any], config: RunnableConfig) -> CoachState:
    return {"results": [_run(state, config, state["step"])]}  # type: ignore[arg-type]


def propose_launch(state: CoachState, config: RunnableConfig) -> CoachState:
    step = state["plan"]["steps"][state["cursor"]]
    actor = actor_of(config)
    profile = ctx.build(actor, "interview_launch", conversation=_conversation(state),
                        message=state["message"])["profile"]
    result = interview_launcher.propose(actor, _conversation(state), Message.objects.get(pk=state["message_id"]),
                                        step.get("args", {}), profile, thread_id=config["configurable"]["thread_id"])
    out: CoachState = {"results": [result.model_dump(mode="json")], "cursor": state["cursor"] + 1}
    if result.status == "awaiting_confirmation":
        out["launch_id"] = result.data["launch_id"]
    return out


def await_confirmation(state: CoachState) -> CoachState:
    """Stop here; the candidate's answer comes back as {"accept": bool, "consents": [...]}."""
    decision = interrupt({"launch_id": state["launch_id"]})
    return {"shown": len(state.get("results", [])), "decision": decision}


def launch(state: CoachState, config: RunnableConfig) -> CoachState:
    decision = state.get("decision") or {}
    result = interview_launcher.confirm(actor_of(config), state["launch_id"], bool(decision.get("accept")),
                                        list(decision.get("consents", [])))
    return {"results": [result.model_dump(mode="json")]}
