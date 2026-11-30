"""Deterministic scoring the report relies on. The model proposes dimension scores for conversational interviews;
this code enforces the rubric (only its dimensions, its weights) and computes the overall score itself. MCQ is
scored here entirely, without a model."""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from typing import Any

from ai_interview.models import Turn

RUBRICS = Path(__file__).resolve().parent / "rubrics"


@cache
def rubric(name: str) -> dict[str, Any]:
    return json.loads((RUBRICS / f"{name}.json").read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def weighted_overall(dimensions: dict[str, float], rubric_name: str = "conversational_v1") -> tuple[dict, float]:
    """Keep only the rubric's dimensions (missing ones fall back to the mean of the others) and weight them."""
    r = rubric(rubric_name)
    known = {k: max(0.0, min(100.0, float(v))) for k, v in dimensions.items() if k in r["dimensions"]}
    fallback = sum(known.values()) / len(known) if known else 0.0
    full = {k: round(known.get(k, fallback), 1) for k in r["dimensions"]}
    overall = sum(full[k] * w for k, w in r["weights"].items())
    return full, round(overall, 1)


def mcq_summary(turns: list[Turn]) -> dict[str, Any]:
    points = sum(int((t.evaluation or {}).get("points", 0)) for t in turns)
    max_points = sum(int((t.evaluation or {}).get("max_points", 1)) for t in turns) or 1
    by_topic: dict[str, list[bool]] = {}
    for t in turns:
        by_topic.setdefault(t.topic or "general", []).append(bool((t.evaluation or {}).get("correct")))
    topics = {k: round(100 * sum(v) / len(v), 1) for k, v in by_topic.items()}
    return {"overall": round(100 * points / max_points, 1), "points": points, "max_points": max_points,
            "correct": sum(1 for t in turns if (t.evaluation or {}).get("correct")), "answered": len(turns),
            "timed_out": sum(1 for t in turns if t.status == Turn.Status.TIMED_OUT), "by_topic": topics}


# ---- conversational v2: scores computed from the per-answer reviews and the fixed checks -----------------------------
ADDRESSED = {"fully": 100.0, "partly": 50.0, "not": 0.0}
COVERED = {"shown": 100.0, "partly": 50.0, "not_shown": 0.0}


def _mean(values: list[float], default: float = 0.0) -> float:
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else default


def conversational_scores(answers: list[dict[str, Any]], checks: dict[str, Any],
                          coverage: list[dict[str, Any]]) -> tuple[dict[str, float], float, list[str]]:
    """answers: [{"review": AnswerReview dict | None, "checks": signals.answer_checks(...)}].
    Returns (dimensions, overall, notes): every adjustment is listed in notes so the report can show why."""
    notes: list[str] = []
    answers = [a for a in answers if not a["checks"].get("background")]  # other voices: not the candidate
    reviewed = [a for a in answers if a["review"] and not a["checks"]["off_topic"]]
    rv = [a["review"] for a in reviewed]
    # every answer counts: correctness where there is a right answer (technical ones), depth always
    dims = {
        "technical_depth": _mean([_mean([r["correctness"], r["depth"]]) for r in rv]),
        "problem_solving": _mean([_mean([r["reasoning"], r["depth"]]) for r in rv]),
        "communication": _mean([_mean([r["clarity"], r["structure"]]) for r in rv]),
        "evidence": _mean([r["evidence"] for r in rv]),
    }
    if checks["avg_filler_rate"] > 0.08:
        dims["communication"] -= 10
        notes.append("Communication -10: heavy filler words (over 8% of words).")
    if checks["too_short_share"] + checks["rambling_share"] > 0.3:
        dims["communication"] -= 5
        notes.append("Communication -5: many answers were too short or rambling.")
    if checks["answered"] and checks["metrics_share"] < 0.3:
        dims["evidence"] -= 5
        notes.append("Evidence -5: fewer than a third of answers mentioned a number or result.")
    relevance = [0.0 if a["checks"]["off_topic"] else ADDRESSED[a["review"]["addressed"]]
                 for a in answers if a["review"] or a["checks"]["off_topic"]]
    dims["relevance"] = _mean(relevance)
    if checks.get("background_noise"):
        notes.append(f"{checks['background_noise']} answer(s) were other voices, not the candidate - left out.")
    if checks["off_topic_answers"]:
        notes.append(f"Relevance: {checks['off_topic_answers']} off-topic answer(s) counted as 0.")
    if coverage:
        dims["role_fit"] = _mean([COVERED[c["status"]] for c in coverage])
    else:
        dims["role_fit"] = _mean([dims["technical_depth"], dims["problem_solving"]])
        notes.append("Role fit: no job description, so it is the mean of technical depth and problem solving.")
    full, overall = weighted_overall(dims, "conversational_v2")
    return full, overall, notes


def readiness(overall: float, rubric_name: str = "conversational_v2") -> str:
    return next(label for floor, label in rubric(rubric_name)["readiness"] if overall >= floor)
