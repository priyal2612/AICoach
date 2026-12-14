"""Interview Q&A preparation: practice questions with model answers, and feedback that improves the candidate's own
answer. Conversational preparation - not a timed or formally evaluated interview (that is AI Interview)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator


class QnaArgs(BaseModel):
    role: str = Field(min_length=1, max_length=120)
    seniority: Literal["junior", "mid", "senior"] = "mid"
    focus: Literal["mixed", "technical", "behavioral", "hr", "situational"] = "mixed"
    topics: str = Field(default="", max_length=300)
    count: int = Field(default=5, ge=1, le=12)
    question: str = Field(default="", max_length=600, description="set to get feedback on an answer to this question")
    answer: str = Field(default="", max_length=6000, description="the candidate's practice answer to improve")

    @model_validator(mode="before")
    @classmethod
    def _tolerant(cls, data: object) -> object:
        """The router's arguments are a model's words: an unknown focus becomes mixed (its words go to topics) and an
        unknown seniority mid, instead of failing the whole reply."""
        if not isinstance(data, dict):
            return data
        data = dict(data)
        focus = str(data.get("focus") or "mixed").strip().lower()
        if focus not in ("mixed", "technical", "behavioral", "hr", "situational"):
            data["topics"] = ", ".join(x for x in (str(data.get("topics") or ""), focus) if x)[:300]
            data["focus"] = "mixed"
        if str(data.get("seniority") or "mid").strip().lower() not in ("junior", "mid", "senior"):
            data["seniority"] = "mid"
        return data


class QAItem(BaseModel):
    question: str
    category: Literal["technical", "behavioral", "situational", "hr", "role_specific"]
    why_asked: str
    sample_answer: str
    key_points: list[str] = Field(default=[], max_length=5)
    pitfalls: list[str] = Field(default=[], max_length=3)


class QuestionsOut(BaseModel):
    items: list[QAItem] = Field(min_length=1, max_length=12)


class AnswerFeedbackOut(BaseModel):
    strengths: list[str] = Field(default=[], max_length=3)
    improvements: list[str] = Field(default=[], max_length=4)
    improved_answer: str = Field(description="the candidate's answer, improved, using only facts they gave")
    structure_tip: str = ""
