"""The AI Interview's data contracts: what callers send and get back through ai_interview.public and the HTTP API.
Frozen pydantic models, never Django rows, so the tables can change without breaking callers."""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Mode = Literal["conversational", "mcq", "coding"]
Channel = Literal["text", "voice", "video"]
Purpose = Literal["practice", "assessment"]
Visual = Literal["none"]  # the interviewer is voice-only; an avatar is a later addition
ConsentKind = Literal["recording", "proctoring", "ai_processing"]


class Contract(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


AddedQuestion = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]


class InterviewConfig(Contract):
    """The separate configuration dimensions; domain/policies.py lists which combinations are valid."""

    assessment_mode: Mode = "conversational"
    interaction_channel: Channel = "text"
    purpose: Purpose = "practice"
    proctoring_enabled: bool = False
    recording_enabled: bool = False
    interviewer_visual: Visual = "none"
    language: Literal["en-IN", "hi-IN"] = "en-IN"  # what the candidate answers in; the interviewer speaks English
    role: str = Field(min_length=1, max_length=120)
    seniority: Literal["junior", "mid", "senior"] = "mid"
    focus: Literal["technical", "behavioral", "mixed"] = "mixed"
    topics: list[str] = Field(default=[], max_length=8)
    jd_text: str = Field(default="", max_length=20000)
    resume_text: str = Field(default="", max_length=20000)  # uploaded for this interview (data for the prompts)
    question_limit: int = Field(default=5, ge=1)  # no upper limit (the user's choice); ignored when open_ended
    # conversational: no question count - the interview continues until the candidate ends it (with a report)
    open_ended: bool = False
    # questions the person setting up the interview wants asked, word for word, on top of the planned ones
    custom_questions: list[AddedQuestion] = Field(default_factory=list)


class CreateInterview(Contract):
    config: InterviewConfig
    idempotency_key: str = Field(min_length=8, max_length=120)
    consents: list[ConsentKind] = []  # consents the candidate already gave (e.g. on the Coach's confirmation card)
    source: Literal["direct", "coach"] = "direct"
    source_ref: str = Field(default="", max_length=80)  # the caller's stable id, e.g. "coach_conversation:<id>"


class InterviewPreview(Contract):
    """What starting this interview would take, before anything is created or charged."""

    config: InterviewConfig
    available: bool
    problem: str = ""  # why it can't run as configured
    credits: int = 0
    required_consents: list[str] = []
    consent_text_version: str = ""


class QuestionView(Contract):
    turn_id: UUID
    n: int
    kind: Literal["question", "follow_up", "mcq"]
    topic: str = ""
    question: str
    spoken_text: str = ""  # voice/video: the interviewer's reaction + the question
    options: list[str] = []
    difficulty: str = ""
    deadline_at: dt.datetime | None = None
    notice: str = ""  # a warning the interviewer gave before this question (e.g. off-topic answers)


class Feedback(Contract):
    """Per-answer feedback; returned only when the purpose's policy shows it (practice)."""

    score: float | None = None
    correct: bool | None = None
    summary: str = ""
    strengths: list[str] = []
    gaps: list[str] = []
    explanation: str = ""  # MCQ


class SessionView(Contract):
    id: UUID
    status: str
    version: int
    config: InterviewConfig
    source: str
    credits: int
    missing_consents: list[str]
    current_question: QuestionView | None
    answered: int
    question_limit: int
    started_at: dt.datetime | None
    deadline_at: dt.datetime | None
    ended_at: dt.datetime | None
    end_reason: str = ""


class TurnResult(Contract):
    session: SessionView
    feedback: Feedback | None = None
    next_question: QuestionView | None = None
    done: bool = False


class ReportView(Contract):
    session_id: UUID
    status: Literal["pending", "ready", "failed"]
    overall: float | None = None
    dimensions: dict[str, float] = {}
    strengths: list[str] = []
    improvements: list[str] = []
    practice_topics: list[str] = []
    summary: str = ""
    per_question: list[dict] = []
    rubric_version: str = ""
    readiness: str = ""
    confidence: str = ""
    recommendation: str = ""
    jd_coverage: list[dict] = []
    checks: dict = {}
    # the candidate's own view of what proctoring observed (proctoring/activity.py); None when not proctored
    proctoring: dict | None = None


class ReportSummary(Contract):
    """The limited view another module (the Coach) may read: no transcript, no recordings, no proctoring data."""

    session_id: UUID
    role: str
    assessment_mode: str
    purpose: str
    overall: float | None
    strengths: list[str]
    improvements: list[str]
    practice_topics: list[str]
    completed_at: dt.datetime | None
