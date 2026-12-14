"""AI Coach's contracts: what a capability returns to the graph, and what a chat turn returns to the client."""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

Capability = Literal[
    "guidance", "roadmap", "interview_qna", "resume_checker", "resume_builder", "interview_launch",
    "skill_gaps", "artifact", "outreach", "drill", "plan_update"
]


class Card(BaseModel):
    """A structured block the UI renders under the reply (a roadmap, a resume check, a launch confirmation ...)."""

    model_config = ConfigDict(frozen=True)

    type: str
    data: dict[str, Any]


class CapabilityResult(BaseModel):
    """What every capability returns. `text` goes into the reply; `data` is the minimal output a later step may use
    (e.g. the resume checker's top issues for the resume builder) - never the whole conversation."""

    capability: Capability
    status: Literal["done", "needs_info", "awaiting_confirmation", "error"] = "done"
    text: str = ""
    cards: list[Card] = []
    data: dict[str, Any] = {}


class ChatReply(BaseModel):
    conversation_id: UUID
    message_id: UUID
    text: str
    cards: list[Card] = []
    mode: str  # how the router handled it: single | sequential | parallel | clarify
    capabilities: list[str] = Field(default_factory=list)
    awaiting_confirmation: UUID | None = None  # an InterviewLaunch to confirm or decline
