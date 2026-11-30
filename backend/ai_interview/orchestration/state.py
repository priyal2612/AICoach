"""The interview graph's state. Small on purpose: everything durable (questions, answers, scores) is in the
session's rows; the state only says where the run is. Live objects (the actor) travel in the run config."""

from __future__ import annotations

from typing import Any, TypedDict


class InterviewState(TypedDict, total=False):
    session_id: str
    turn_id: str  # the question now waiting for an answer
    topic_index: int  # conversational: which planned topic
    follow_ups: int  # conversational: follow-ups asked on the current topic
    decision: str  # after an answer: "follow_up" | "next" | "complete"
    follow_up_question: str
    warnings: int  # conversational: off-topic warnings given so far (graph.redirect)
    redirect_reason: str  # conversational: why the question is asked again - off_topic | background
    skip_planned: bool  # conversational: the interviewer wrapped up the planned part early (added questions remain)
    reaction: str  # what the interviewer says about the last answer before the next question
    difficulty: str  # MCQ: the level of the next question (adaptive)
    asked_refs: list[str]  # MCQ: bank items already used
    error: dict[str, Any]
