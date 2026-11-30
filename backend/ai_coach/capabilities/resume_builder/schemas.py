"""Resume builder input and output."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ResumeFacts(BaseModel):
    """What the candidate entered themselves: the only facts a built resume may use (besides their profile)."""

    full_name: str = Field(default="", max_length=120)
    contact: str = Field(default="", max_length=300)
    headline: str = Field(default="", max_length=200)
    summary: str = Field(default="", max_length=2000)
    experience: str = Field(default="", max_length=12000)
    projects: str = Field(default="", max_length=6000)
    education: str = Field(default="", max_length=3000)
    skills: str = Field(default="", max_length=2000)
    certifications: str = Field(default="", max_length=2000)


class BuildArgs(BaseModel):
    mode: Literal["build", "improve"] = "improve"
    target_role: str = Field(default="", max_length=120)
    job_description: str = Field(default="", max_length=20000)
    instructions: str = Field(default="", max_length=2000)
    style: Literal["concise", "detailed"] = "concise"
    facts: ResumeFacts | None = None  # build mode
    resume_text: str = Field(default="", max_length=60000)  # improve mode; empty = the saved resume


class ResumeDraftOut(BaseModel):
    markdown: str = Field(min_length=20)
