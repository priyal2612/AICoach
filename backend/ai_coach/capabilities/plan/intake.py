"""Time and timeline intake: how many hours a week, and by when the candidate wants to be ready. The answers are
saved (CoachPreferences) and reused by every plan; a plan can still override them."""

from __future__ import annotations

import datetime as dt
from typing import Any, Literal

from pydantic import BaseModel, Field

from ai_coach.models import CoachPreferences
from platform_core.security.actor import ActorRef, user_id

HoursBand = Literal["2-3", "4-6", "7+"]
Readiness = Literal["3m", "6m", "none"]
TimeOfDay = Literal["morning", "lunch", "evening"]

HOURS: dict[str, float] = {"2-3": 2.5, "4-6": 5.0, "7+": 8.0}  # the hours a week a band plans for
WEEKS: dict[str, int | None] = {"3m": 13, "6m": 26, "none": None}
LIGHTER = {"7+": "4-6", "4-6": "2-3"}
# study days when the candidate hasn't chosen (0 = Monday): spread out, a weekend day for the long sessions
DEFAULT_DAYS: dict[str, list[int]] = {"2-3": [1, 3, 5], "4-6": [0, 1, 3, 5, 6], "7+": [0, 1, 2, 3, 5, 6]}

OPTIONS = {
    "hours_band": [{"value": "2-3", "label": "2\u20133 hrs"}, {"value": "4-6", "label": "4\u20136 hrs"},
                   {"value": "7+", "label": "7+ hrs"}],
    "readiness": [{"value": "3m", "label": "3 months"}, {"value": "6m", "label": "6 months"},
                  {"value": "none", "label": "No rush"}],
}


class IntakeIn(BaseModel):
    hours_band: HoursBand
    readiness: Readiness
    days: list[int] | None = None
    time_of_day: TimeOfDay | None = None
    timezone: str | None = None


def band_for_hours(hours: float) -> str:
    return "2-3" if hours <= 3 else "4-6" if hours <= 6 else "7+"


def target_date(readiness: str, today: dt.date | None = None) -> dt.date | None:
    weeks = WEEKS.get(readiness)
    return None if weeks is None else (today or dt.date.today()) + dt.timedelta(weeks=weeks)


def get(actor: ActorRef) -> CoachPreferences | None:
    return CoachPreferences.objects.filter(user_id=user_id(actor)).first()


def save(actor: ActorRef, answers: IntakeIn) -> CoachPreferences:
    fields: dict[str, Any] = {"hours_band": answers.hours_band, "readiness": answers.readiness}
    if answers.days is not None:
        fields["days"] = sorted({d for d in answers.days if 0 <= d <= 6})
    if answers.time_of_day:
        fields["time_of_day"] = answers.time_of_day
    if answers.timezone:
        fields["timezone"] = answers.timezone[:60]
    prefs, _ = CoachPreferences.objects.update_or_create(user_id=user_id(actor), defaults=fields)
    return prefs


def as_dict(p: CoachPreferences | None) -> dict[str, Any] | None:
    if p is None:
        return None
    return {"hours_band": p.hours_band, "readiness": p.readiness, "days": p.days or DEFAULT_DAYS[p.hours_band],
            "time_of_day": p.time_of_day, "timezone": p.timezone}


def card(goal: str, goal_type: str) -> dict[str, Any]:
    """The intake card: one tap each for hours and readiness; the plan is built when both are answered."""
    return {"goal": goal, "goal_type": goal_type, "options": OPTIONS,
            "question": f"Before I plan **{goal}**: how much time can you give it, and by when do you want to be "
                        "ready?"}


def label(field: str, value: str) -> str:
    return next((o["label"] for o in OPTIONS[field] if o["value"] == value), value)


class IntakeAnswerIn(IntakeIn):
    """The chips under a plan request in the chat: the answers, and the plan they were asked for."""

    goal: str = Field(min_length=1, max_length=120)
    goal_type: Literal["skill", "role", "certification", "preparation"] = "skill"
