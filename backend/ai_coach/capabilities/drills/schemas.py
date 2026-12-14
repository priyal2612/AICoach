"""Drill input and the model's structured outputs."""

from __future__ import annotations

from pydantic import BaseModel, Field


class DrillArgs(BaseModel):
    kind: str = Field(default="", max_length=24)
    role: str = Field(default="", max_length=120)
    focus: str = Field(default="", max_length=300)


class AnswerIn(BaseModel):
    answer: str = Field(min_length=1, max_length=4000)


class ScenarioOut(BaseModel):
    setting: str = Field(max_length=500, description="the situation, in two or three sentences")
    counterpart: str = Field(max_length=120, description="who the candidate is talking to")
    goal: str = Field(max_length=200, description="what a good outcome is")
    opening: str = Field(max_length=500, description="the counterpart's first line, in their voice")


class DimensionScore(BaseModel):
    dimension: str
    score: int = Field(ge=1, le=5)
    quote: str = Field(default="", max_length=200, description="the candidate's own words that justify the score")


class DrillFeedbackOut(BaseModel):
    scores: list[DimensionScore] = Field(min_length=1, max_length=6)
    went_well: list[str] = Field(default=[], max_length=3)
    improve: list[str] = Field(default=[], max_length=3)
    stronger_response: str = Field(max_length=800)
    next_prompt: str = Field(default="", max_length=500, description="the counterpart's next line, pushing further")
