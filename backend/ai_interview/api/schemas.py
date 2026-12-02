"""HTTP request bodies. Responses are the contracts in domain/entities.py."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from ai_interview.domain.entities import ConsentKind, InterviewConfig


class CreateIn(BaseModel):
    config: InterviewConfig
    consents: list[ConsentKind] = []
    source: Literal["direct", "coach"] = "direct"  # the Coach's HTTP client sends "coach"
    source_ref: str = Field(default="", max_length=80)


class ConsentsIn(BaseModel):
    granted: list[ConsentKind] = Field(min_length=1)


class AnswerIn(BaseModel):
    turn_id: UUID
    text: str = Field(default="", max_length=8000)
    option: int | None = Field(default=None, ge=0, le=9)  # MCQ; null = no answer (the time ran out)


class CancelTurnIn(BaseModel):
    reason: str = Field(default="candidate interrupted", max_length=120)


class ProctoringEventIn(BaseModel):
    kind: Literal["tab_hidden", "window_blur", "fullscreen_exit", "paste", "copy", "camera_off", "mic_muted",
                  "no_face_visible", "multiple_faces", "looking_away", "phone_visible", "book_visible",
                  "another_person"]
    at: str  # ISO 8601, the browser's clock
    duration_ms: int = Field(default=0, ge=0, le=3_600_000)


class ProctoringBatchIn(BaseModel):
    events: list[ProctoringEventIn] = Field(min_length=1, max_length=100)


class ReviewIn(BaseModel):
    decision: Literal["dismissed", "upheld"]
    note: str = Field(min_length=3, max_length=2000)
