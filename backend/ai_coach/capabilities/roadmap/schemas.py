"""Roadmap input and the model's structured output."""

from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class RoadmapArgs(BaseModel):
    goal: str = Field(min_length=2, max_length=200, description="a skill, target role, certification or goal")
    goal_type: Literal["skill", "role", "certification", "preparation"] = "skill"
    current_level: Literal["beginner", "intermediate", "advanced"] = "beginner"
    hours_per_week: int = Field(default=5, ge=1, le=60)
    target_date: dt.date | None = None
    # an interview to prepare for (goal_type preparation): the company and the role, so the plan follows that loop
    company: str = Field(default="", max_length=80)
    role: str = Field(default="", max_length=120)
    # the intake answers (plan/intake.py); when given they set hours_per_week and target_date
    hours_band: Literal["2-3", "4-6", "7+"] | None = None
    readiness: Literal["3m", "6m", "none"] | None = None

    @field_validator("target_date")
    @classmethod
    def _not_past(cls, value: dt.date | None) -> dt.date | None:
        """A date already gone is a mistake (a model without today's date): plan without one rather than squeeze
        the roadmap into "1 week"."""
        return value if value is None or value > dt.date.today() else None


class TaskOut(BaseModel):
    title: str = Field(max_length=200)
    kind: Literal["learn", "practice", "proof", "outreach", "drill"]
    minutes: int = Field(ge=15, le=240)
    skills: list[str] = Field(default=[], max_length=5)
    leverage: Literal["low", "medium", "high"] = Field(description="how much it moves a recruiter's view")
    needs_others: bool = Field(default=False, description="true when it depends on another person (crit, shadowing)")
    artifact: str = Field(default="", description="for a proof task: an artifact template kind, or empty")


class StepOut(BaseModel):
    title: str
    objective: str
    est_hours: float = Field(gt=0, le=200)
    subtopics: list[str] = Field(default=[], max_length=8)
    milestone: str = Field(description="a checkpoint project or exercise that proves the step is done")
    skills: list[str] = Field(default=[], max_length=5, description="skill names, used to pick catalog resources")
    tasks: list[TaskOut] = Field(default=[], max_length=10, description="the stage's concrete tasks, in order")


class RoadmapOut(BaseModel):
    # one step is a valid plan for a short goal; a long note is trimmed - a model's small slips there used to fail
    # the whole roadmap ("The answer did not match the expected shape")
    steps: list[StepOut] = Field(min_length=1, max_length=12)
    note: str = Field(default="", description="one sentence on how to use the plan")

    @field_validator("note")
    @classmethod
    def _short_note(cls, value: str) -> str:
        return value if len(value) <= 300 else value[:297].rsplit(" ", 1)[0] + "..."
