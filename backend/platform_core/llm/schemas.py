"""Structured outputs shared by every app. Each task's own output model lives with its capability."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ToolCall(BaseModel):
    name: str
    arguments: str = Field(description="the tool's arguments as one JSON object, e.g. {\"topic\": \"SQL\"}")


class AgentStep(BaseModel):
    """One agent round: call tools (their results come back in the next round's input) or answer."""

    reply: str = Field(description="markdown answer; empty while calling tools")
    tool_calls: list[ToolCall] = Field(default=[], max_length=4, description="empty when replying")
