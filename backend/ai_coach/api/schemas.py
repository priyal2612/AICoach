"""HTTP request bodies of the Coach API (capability endpoints reuse the capabilities' own input schemas)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=20000)


class DecisionIn(BaseModel):
    accept: bool
    consents: list[Literal["recording", "proctoring", "ai_processing"]] = []


class StepIn(BaseModel):
    status: Literal["todo", "in_progress", "done", "skipped"]
