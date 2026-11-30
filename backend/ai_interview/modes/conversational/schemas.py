"""Structured outputs of the conversational interviewer's model calls (strict JSON schemas: name every field)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class PlannedTopic(BaseModel):
    title: str = Field(description="what the question will probe, e.g. 'designing a REST API'")
    kind: str = Field(description="technical | behavioral | situational")


class PlanOut(BaseModel):
    topics: list[PlannedTopic] = Field(min_length=1)


class QuestionOut(BaseModel):
    question: str = Field(description="exactly one question, as it is said aloud; no lists, no markdown")
    reaction: str = Field(default="", max_length=300,
                          description="one short natural sentence reacting to the previous answer; empty at the start")


class QuickEvaluation(BaseModel):
    score: float = Field(ge=0, le=100)
    summary: str = Field(max_length=400)
    strengths: list[str] = Field(default=[], max_length=3)
    gaps: list[str] = Field(default=[], max_length=3)
    next_move: Literal["follow_up", "next", "wrap_up"] = Field(
        description="follow_up: probe this answer once more; next: move to the next topic; wrap_up: enough evidence")
    follow_up_question: str = Field(default="", description="the single follow-up to ask when next_move=follow_up")
    reaction: str = Field(default="", max_length=300, description="a spoken reaction; never a score or verdict")
    relevance: Literal["relevant", "off_topic", "background"] = Field(
        default="relevant", description="off_topic: jokes, banter, deliberately unrelated or inappropriate talk; "
                                        "background: not the candidate answering (other voices, TV, side talk)")


class TurnJudgement(BaseModel):
    """Voice interviews: what to do when the candidate pauses (media/turn_taking.py)."""

    state: Literal["complete", "incomplete", "need_time", "clarify", "background"]
    say: str = Field(default="", max_length=400, description="what the interviewer says for need_time / clarify")
