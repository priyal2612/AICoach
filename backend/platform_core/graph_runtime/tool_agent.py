"""The tool-calling agent, as a LangGraph graph: agent ⇄ tools, until the agent replies or runs out of rounds.

    START → agent ─┬→ tools → agent …     (the step asked for tools, and rounds are left)
                   └→ END                   (a reply, or the last round)

knxt.ai.public has no provider-native tool calling, so the agent node answers each round with an AgentStep through
the gateway (platform_core.llm.gateway.generate): either tool_calls (the tools node runs them; their results go into the
next round's input as tool_results) or a reply. That works the same on every provider LiteLLM routes to, keeps usage,
cost and quota in the gateway, and needs no change to the frozen AI contract. LangGraph supplies the graph, not the
model: no LangChain chat model is used.

The executor runs the agent's allow-listed tools (e.g. ai_coach/capabilities/guidance/tools.py). It must return a
JSON-safe dict and never raise: errors go back to the model as {"error": ...} so it can explain them. A tool outside
the agent's list is refused by the executor, whatever the model asks. The actor and the executor travel in the run's
config, never in the state.

Use an agent only where the model must choose tools dynamically (Coach guidance). Fixed workflows are plain
services or deterministic graph nodes.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import cache
from typing import Any, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from platform_core.llm import gateway as ai
from platform_core.llm.schemas import AgentStep
from platform_core.security.actor import ActorRef

MAX_ROUNDS = 5  # tool rounds per agent run; then it must answer with what it has
MAX_CALLS_PER_ROUND = 4

Executor = Callable[[str, dict[str, Any]], dict[str, Any]]


@dataclass
class AgentRun:
    reply: str
    tool_events: list[dict[str, Any]] = field(default_factory=list)
    latency_ms: int = 0


class AgentState(TypedDict, total=False):
    input: dict[str, Any]  # the task input; tool_results is added each round
    results: list[dict[str, Any]]  # every tool call so far with its result, as the model sees them
    events: list[dict[str, Any]]  # every tool call so far, for the trace
    rounds: int  # model calls made
    calls: list[dict[str, Any]]  # the tool calls the last step asked for
    reply: str


def _arguments(text: str) -> dict[str, Any] | None:
    try:
        value = json.loads(text or "{}")
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def _cfg(config: RunnableConfig) -> dict[str, Any]:
    return config["configurable"]  # type: ignore[no-any-return]


def agent_node(state: AgentState, config: RunnableConfig) -> AgentState:
    c = _cfg(config)
    step = ai.generate(c["actor"], c["task"], {**state["input"], "tool_results": state.get("results", [])}, AgentStep)
    rounds = state.get("rounds", 0) + 1
    last = rounds > c["max_rounds"]  # out of tool rounds: whatever it wrote is the answer
    calls = [] if last else [{"name": t.name, "arguments": t.arguments} for t in step.tool_calls[:MAX_CALLS_PER_ROUND]]
    return {"rounds": rounds, "calls": calls, "reply": step.reply.strip()}


def tools_node(state: AgentState, config: RunnableConfig) -> AgentState:
    executor: Executor = _cfg(config)["executor"]
    results, events = list(state.get("results", [])), list(state.get("events", []))
    for call in state["calls"]:
        args = _arguments(call["arguments"])
        out = {"error": "arguments must be one JSON object"} if args is None else executor(call["name"], args)
        events.append({"name": call["name"], "input": args or {}, "ok": "error" not in out})
        results.append({"tool": call["name"], "arguments": args or {}, "result": out})
    return {"results": results, "events": events, "calls": []}


def needs_tools(state: AgentState) -> str:
    return "tools" if state.get("calls") else END


@cache
def graph() -> CompiledStateGraph:
    g = StateGraph(AgentState)
    g.add_node("agent", agent_node)
    g.add_node("tools", tools_node)
    g.add_edge(START, "agent")
    g.add_conditional_edges("agent", needs_tools, ["tools", END])
    g.add_edge("tools", "agent")
    return g.compile(name="tool_agent")


def run(actor: ActorRef, task: str, input: dict[str, Any], executor: Executor,
        max_rounds: int = MAX_ROUNDS) -> AgentRun:
    """Run one agent (a task registered with an AgentStep output) until it replies or runs out of rounds."""
    started = time.monotonic()
    config: RunnableConfig = {
        "configurable": {"actor": actor, "task": task, "executor": executor, "max_rounds": max_rounds},
        "recursion_limit": 2 * max_rounds + 4}
    out = graph().invoke({"input": input}, config)
    return AgentRun(reply=out.get("reply", ""), tool_events=out.get("events", []),
                    latency_ms=int((time.monotonic() - started) * 1000))
