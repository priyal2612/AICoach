"""Business rules the application enforces - never the model.

* Which configurations exist (VALID_COMBINATIONS): the dimensions stay separate, and only listed combinations run.
* What the candidate sees during the session (feedback, explanations, hints, retries) by purpose.
* Credits per session, question limits, timers, required consents.
"""

from __future__ import annotations

from dataclasses import dataclass

from ai_interview.models import InterviewSession
from platform_core.errors import KnxtError, ValidationFailed

M, C, P, V = (InterviewSession.Mode, InterviewSession.Channel, InterviewSession.Purpose, InterviewSession.Visual)


class FeatureUnavailable(KnxtError):
    status, code, title = 501, "feature_unavailable", "This interview type is not available yet"


@dataclass(frozen=True)
class Combination:
    mode: str
    channel: str
    visuals: tuple[str, ...]
    purposes: tuple[str, ...] = (P.PRACTICE, P.ASSESSMENT)
    proctoring: tuple[str, ...] = ()  # the purposes proctoring may be switched on for
    recording: bool = False  # recording may be switched on
    available: bool = True


VALID_COMBINATIONS = (
    Combination(M.MCQ, C.TEXT, (V.NONE,), proctoring=(P.ASSESSMENT,)),
    Combination(M.CONVERSATIONAL, C.TEXT, (V.NONE,)),
    Combination(M.CONVERSATIONAL, C.VOICE, (V.NONE,), recording=True),
    # video = the candidate's camera; the interviewer stays voice-only (an interviewer avatar is planned later).
    # Any video interview may be proctored, practice included (a candidate can rehearse a proctored round).
    Combination(M.CONVERSATIONAL, C.VIDEO, (V.NONE,), proctoring=(P.PRACTICE, P.ASSESSMENT), recording=True),
    Combination(M.CODING, C.TEXT, (V.NONE,), proctoring=(P.ASSESSMENT,), available=False),  # sandbox not built yet
)

CREDITS: dict[tuple[str, str], int] = {(M.MCQ, C.TEXT): 1, (M.CONVERSATIONAL, C.TEXT): 1,
                                       (M.CONVERSATIONAL, C.VOICE): 2, (M.CONVERSATIONAL, C.VIDEO): 3,
                                       (M.CODING, C.TEXT): 2}
# The fewest questions per mode; there is no upper limit (the user chooses how many).
MIN_QUESTIONS: dict[str, int] = {M.CONVERSATIONAL: 1, M.MCQ: 1, M.CODING: 1}
MCQ_SECONDS_PER_QUESTION = {"easy": 45, "medium": 75, "hard": 120}
ANSWER_GRACE_S = 3  # network slack after a deadline
MAX_FOLLOW_UPS_PER_TOPIC = 2
MIN_QUESTIONS_BEFORE_WRAP_UP = 3  # the interviewer may end early only after this many main questions (and 60 %)
CONSENT_TEXT_VERSION = "2026-11-v1"


@dataclass(frozen=True)
class Visibility:
    """What the candidate sees before the report (the report itself always shows everything)."""

    feedback_after_each_answer: bool
    mcq_explanations: bool
    hints: bool
    retries: bool


VISIBILITY = {
    P.PRACTICE: Visibility(feedback_after_each_answer=True, mcq_explanations=True, hints=True, retries=False),
    P.ASSESSMENT: Visibility(feedback_after_each_answer=False, mcq_explanations=False, hints=False, retries=False),
}


def combination(mode: str, channel: str) -> Combination | None:
    return next((c for c in VALID_COMBINATIONS if c.mode == mode and c.channel == channel), None)


def validate(mode: str, channel: str, purpose: str, visual: str, proctoring: bool, recording: bool,
             question_limit: int) -> None:
    combo = combination(mode, channel)
    if combo is None:
        raise ValidationFailed(f"A {mode} interview can't run over {channel}.")
    if not combo.available:
        raise FeatureUnavailable(f"{mode.title()} interviews are not available yet.")
    if visual not in combo.visuals:
        raise ValidationFailed(f"interviewer_visual must be one of {', '.join(combo.visuals)} for {channel}.")
    if purpose not in combo.purposes:
        raise ValidationFailed(f"purpose must be one of {', '.join(combo.purposes)}.")
    if proctoring and purpose not in combo.proctoring:
        raise ValidationFailed("Proctoring is available for video interviews and MCQ assessments only.")
    if recording and not combo.recording:
        raise ValidationFailed("This interview type can't be recorded.")
    if question_limit < MIN_QUESTIONS[mode]:
        raise ValidationFailed(f"question_limit must be at least {MIN_QUESTIONS[mode]}.")


def required_consents(session: InterviewSession) -> set[str]:
    """Consents the candidate must give before the session can start."""
    needed = {"ai_processing"}
    if session.recording_enabled:
        needed.add("recording")
    if session.proctoring_enabled:
        needed.add("proctoring")
    return needed


def credits_for(mode: str, channel: str) -> int:
    return CREDITS[(mode, channel)]


def visibility(session: InterviewSession) -> Visibility:
    return VISIBILITY[session.purpose]  # type: ignore[index]
