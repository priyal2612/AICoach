"""MCQ question items, generated when the reviewed bank has too few for a topic and level."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class McqItem(BaseModel):
    question: str
    options: list[str] = Field(min_length=4, max_length=4)
    correct_index: int = Field(ge=0, le=3)
    explanation: str
    difficulty: Literal["easy", "medium", "hard"]


class McqItemsOut(BaseModel):
    items: list[McqItem] = Field(min_length=1, max_length=15)
