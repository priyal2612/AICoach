"""Skill-gap input and the model's structured output."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class GapsArgs(BaseModel):
    role: str = Field(min_length=2, max_length=120, description="the target role, e.g. Design Lead")
    focus: str = Field(default="", max_length=200)


class GapOut(BaseModel):
    name: str = Field(max_length=60, description="a short skill or competency name, e.g. Mentoring")
    category: Literal["leadership", "craft", "domain", "tools", "communication"]
    recruiter_importance: int = Field(ge=1, le=5, description="how much recruiters for the role weigh it (5 = must)")
    current_level: Literal["none", "some", "strong"] = Field(description="what the profile shows today")
    why_recruiters_care: str = Field(max_length=240)
    evidence_to_show: str = Field(max_length=240, description="the proof a recruiter would accept")


class GapsOut(BaseModel):
    gaps: list[GapOut] = Field(min_length=1, max_length=10)
