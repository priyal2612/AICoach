"""How every graph run is configured: which thread (checkpoint) it continues, who is acting, the step limit, and
the tags that tie its model calls to a usage record. The actor and other live objects travel in `configurable`,
never in graph state (state is serialised into checkpoints)."""

from __future__ import annotations

from typing import Any

from langchain_core.runnables import RunnableConfig

from platform_core.security.actor import ActorRef

DEFAULT_RECURSION_LIMIT = 40


def run_config(actor: ActorRef, *, thread_id: str | None = None, graph: str, recursion_limit: int | None = None,
               **live: Any) -> RunnableConfig:
    configurable: dict[str, Any] = {"actor": actor, **live}
    if thread_id:
        configurable["thread_id"] = thread_id
    return {"configurable": configurable, "recursion_limit": recursion_limit or DEFAULT_RECURSION_LIMIT,
            "run_name": graph, "tags": [graph], "metadata": {"graph": graph}}


def actor_of(config: RunnableConfig) -> ActorRef:
    return config["configurable"]["actor"]  # type: ignore[no-any-return]
