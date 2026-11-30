"""The report's structured output. Dimension names come from the rubric (evaluation/rubrics/)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class DimensionScore(BaseModel):
    name: str
    score: float = Field(ge=0, le=100)


class QuestionComment(BaseModel):
    n: int
    score: float = Field(ge=0, le=100)
    comment: str


class ReportOut(BaseModel):
    dimensions: list[DimensionScore] = Field(min_length=1, max_length=8)
    overall: float = Field(ge=0, le=100)
    strengths: list[str] = Field(max_length=3)
    improvements: list[str] = Field(max_length=3)
    practice_topics: list[str] = Field(default=[], max_length=4)
    per_question: list[QuestionComment] = []
    summary: str


# ---- v2: a review per answer, scores computed by code, a report that explains them ----------------------------------
class AnswerReview(BaseModel):
    """One answer, reviewed in the background (evaluation/answer_review.py)."""

    addressed: Literal["fully", "partly", "not"]
    kind: Literal["technical", "behavioral", "situational", "other"]
    correctness: float | None = Field(default=None, ge=0, le=100)
    depth: float = Field(ge=0, le=100)
    reasoning: float = Field(ge=0, le=100)
    structure: float = Field(ge=0, le=100)
    evidence: float = Field(ge=0, le=100)
    clarity: float = Field(ge=0, le=100)
    key_points_covered: list[str] = Field(default=[], max_length=4)
    key_points_missed: list[str] = Field(default=[], max_length=4)
    red_flags: list[str] = Field(default=[], max_length=3)
    evidence_quote: str = Field(default="", max_length=240)
    stronger_answer: str = Field(default="", max_length=600)
    verdict: str = Field(default="", max_length=300)


class Coverage(BaseModel):
    requirement: str = Field(max_length=160)
    status: Literal["shown", "partly", "not_shown"]
    evidence: str = Field(default="", max_length=240)


class ReportOutV2(BaseModel):
    summary: str
    strengths: list[str] = Field(default=[], max_length=4)
    improvements: list[str] = Field(default=[], max_length=4)
    practice_topics: list[str] = Field(default=[], max_length=5)
    jd_coverage: list[Coverage] = Field(default=[], max_length=10)
    recommendation: str = Field(default="", max_length=500)
