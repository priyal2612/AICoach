"""Resume checker input and the model's structured review."""

from __future__ import annotations

from pydantic import BaseModel, Field


class CheckArgs(BaseModel):
    resume_text: str = Field(default="", max_length=60000)  # empty = the saved resume
    target: str = Field(default="", max_length=200, description="the goal or role to check against")
    job_description: str = Field(default="", max_length=20000)
    job_id: str = Field(default="", max_length=40)


class SectionReview(BaseModel):
    name: str
    score: float = Field(ge=0, le=100)
    feedback: str


class Suggestion(BaseModel):
    priority: int = Field(ge=1, le=10)
    issue: str
    before: str = ""
    after: str = ""


class CheckOut(BaseModel):
    score: float = Field(ge=0, le=100)
    sections: list[SectionReview] = Field(min_length=1, max_length=8)
    suggestions: list[Suggestion] = Field(default=[], max_length=8)
