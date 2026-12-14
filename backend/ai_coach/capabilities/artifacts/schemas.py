"""Artifact input and the model's tailoring of a template."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ArtifactArgs(BaseModel):
    kind: str = Field(default="", max_length=40, description="a template kind (templates.TEMPLATES)")
    role: str = Field(default="", max_length=120)
    context: str = Field(default="", max_length=600, description="what the candidate wants to show or is working on")


class TailoredSection(BaseModel):
    heading: str = Field(max_length=80, description="exactly one of the template's headings")
    prompt: str = Field(max_length=400, description="the guiding question, tailored to the candidate")
    example: str = Field(default="", max_length=300, description="a short example line, using only profile facts")


class ArtifactOut(BaseModel):
    sections: list[TailoredSection] = Field(min_length=1, max_length=10)
    extra_checklist: list[str] = Field(default=[], max_length=3)
