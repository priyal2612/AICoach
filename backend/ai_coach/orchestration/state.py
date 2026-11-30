"""The Coach graph's state for one candidate message. Capability results accumulate (a reducer appends them, also
from parallel branches). Durable records - messages, roadmaps, checks, launches - are saved by the capabilities and
services, not kept here. Live objects (the actor) travel in the run config."""

from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict


class CoachState(TypedDict, total=False):
    conversation_id: str
    message_id: str
    message: str
    plan: dict[str, Any]  # router.validate(): {mode, steps: [{capability, instruction, args}], clarification}
    cursor: int  # sequential: the next step to run
    results: Annotated[list[dict[str, Any]], operator.add]  # CapabilityResult dicts, in completion order
    shown: int  # results already sent to the candidate (before a confirmation pause)
    launch_id: str  # an interview launch waiting for confirmation
    decision: dict[str, Any]  # the candidate's answer to it: {"accept": bool, "consents": [...]}
