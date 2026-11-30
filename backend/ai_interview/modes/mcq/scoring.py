"""MCQ scoring: no model involved. A missing or late answer is wrong; points follow the level."""

from __future__ import annotations

from ai_interview.models import Turn
from ai_interview.modes.mcq.policies import POINTS


def score(turn: Turn) -> tuple[bool, dict]:
    item = turn.question_ref
    correct = (item is not None and turn.status != Turn.Status.TIMED_OUT
               and turn.answer_option is not None and turn.answer_option == item.correct_index)
    evaluation = {"correct": correct, "points": POINTS.get(turn.difficulty, 1) if correct else 0,
                  "max_points": POINTS.get(turn.difficulty, 1), "correct_index": item.correct_index if item else None,
                  "explanation": item.explanation if item else "", "timed_out": turn.status == Turn.Status.TIMED_OUT}
    return correct, evaluation
