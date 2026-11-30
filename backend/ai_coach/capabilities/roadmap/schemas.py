"""Roadmap input and the model's structured output."""

from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import BaseModel, Field


class RoadmapArgs(BaseModel):
    goal: str = Field(min_length=2, max_length=200, description="a skill, target role, certification or goal")
    goal_type: Literal["skill", "role", "certification", "preparation"] = "skill"
    current_level: Literal["beginner", "intermediate", "advanced"] = "beginner"
    hours_per_week: int = Field(default=5, ge=1, le=60)
    target_date: dt.date | None = None


class StepOut(BaseModel):
    title: str
    objective: str
    est_hours: float = Field(gt=0, le=200)
    subtopics: list[str] = Field(default=[], max_length=8)
    milestone: str = Field(description="a checkpoint project or exercise that proves the step is done")
    skills: list[str] = Field(default=[], max_length=5, description="skill names, used to pick catalog resources")


class RoadmapOut(BaseModel):
    steps: list[StepOut] = Field(min_length=2, max_length=12)
    note: str = Field(default="", max_length=300, description="one sentence on how to use the plan")
