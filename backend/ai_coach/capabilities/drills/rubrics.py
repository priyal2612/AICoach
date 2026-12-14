"""The drills and how each is scored (1-5 per dimension). Fixed here so scores mean the same every time."""

from __future__ import annotations

from typing import Any

DRILLS: dict[str, dict[str, Any]] = {
    "stakeholder_pushback": {
        "title": "Stakeholder pushback",
        "brief": "A product or engineering partner pushes back on your design or plan. Hold the line where it "
                 "matters, give where it doesn't, and leave with a decision.",
        "dimensions": ["listening", "evidence", "trade_offs", "clarity", "decision"],
    },
    "mock_crit": {
        "title": "Mock design critique",
        "brief": "You lead a critique of a designer's work. Give feedback tied to goals, ask good questions, and end "
                 "with clear next steps.",
        "dimensions": ["goal_framing", "specificity", "questions", "tone", "next_steps"],
    },
    "leadership_interview": {
        "title": "Leadership interview",
        "brief": "A hiring manager asks leadership questions: mentoring, hiring, conflict, raising the bar.",
        "dimensions": ["structure", "ownership", "evidence", "people_focus", "reflection"],
    },
    "difficult_feedback": {
        "title": "Difficult feedback conversation",
        "brief": "You give hard feedback to someone on your team who isn't meeting the bar.",
        "dimensions": ["directness", "empathy", "specificity", "support", "agreement"],
    },
}
MAX_TURNS = 3
MIN_WORDS = 25  # a shorter answer can't show much: every score is capped at 2


def kinds() -> list[dict[str, str]]:
    return [{"kind": k, "title": str(v["title"]), "brief": str(v["brief"])} for k, v in DRILLS.items()]


def match(text: str) -> str:
    low = text.lower()
    rules = [("crit", "mock_crit"), ("critique", "mock_crit"), ("pushback", "stakeholder_pushback"),
             ("stakeholder", "stakeholder_pushback"), ("feedback", "difficult_feedback"),
             ("leadership", "leadership_interview"), ("interview", "leadership_interview")]
    return next((k for w, k in rules if w in low), "")
