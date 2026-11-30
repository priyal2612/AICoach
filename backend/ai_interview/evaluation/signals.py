"""Fixed checks on the answers - plain code, no model, so they are the same every time and can be explained:

    per answer      words, too short / rambling, numbers or results mentioned, filler words, hedging, "I" vs "we",
                    seconds to answer, off-topic warning, whether it needed a follow-up
    per interview   answered, skipped, off-topic answers, follow-ups, averages and shares of the above

They feed the scores (scoring_service.conversational_scores) and are shown in the report as they are.
"""

from __future__ import annotations

import re
import statistics
from typing import Any

from ai_interview.models import InterviewSession, Turn

TOO_SHORT_WORDS = 25
RAMBLING_WORDS = 350
FILLERS = re.compile(r"\b(um+|uh+|erm|hmm+|like|basically|actually|you know|i mean|sort of|kind of|matlab|toh)\b", re.I)
HEDGES = re.compile(r"\b(i think maybe|not sure|i guess|probably|i don'?t know|maybe|kind of|i'?m not certain)\b", re.I)
METRICS = re.compile(r"\d+(\.\d+)?\s*(%|percent|x\b|ms\b|s\b|sec|seconds|minutes|hours|days|users|customers|requests|"
                     r"rps|qps|k\b|m\b|million|lakh|crore|gb|mb|tb)|\b\d{2,}\b", re.I)
I_WORDS = re.compile(r"\b(i|i'm|i've|i'd|my|me|maine|mera|meri)\b", re.I)
WE_WORDS = re.compile(r"\b(we|we're|we've|our|us|humne|hamara)\b", re.I)


def answer_checks(turn: Turn) -> dict[str, Any]:
    text = turn.answer or ""
    words = len(text.split())
    i_count, we_count = len(I_WORDS.findall(text)), len(WE_WORDS.findall(text))
    seconds = (turn.answered_at - turn.asked_at).total_seconds() if turn.answered_at and turn.asked_at else None
    return {
        "words": words,
        "too_short": words < TOO_SHORT_WORDS,
        "rambling": words > RAMBLING_WORDS,
        "has_metrics": bool(METRICS.search(text)),
        "filler_rate": round(len(FILLERS.findall(text)) / words, 3) if words else 0.0,
        "hedges": len(HEDGES.findall(text)),
        "ownership": "mostly I" if i_count > we_count * 1.5 else "mostly we" if we_count > i_count * 1.5 else "mixed",
        "seconds_to_answer": round(seconds) if seconds is not None else None,
        "off_topic": (turn.evaluation or {}).get("relevance") == "off_topic",
        "background": (turn.evaluation or {}).get("relevance") == "background",  # other voices, not counted
        "follow_up": turn.kind == Turn.Kind.FOLLOW_UP and not turn.notice,
        "repeated_after_warning": bool(turn.notice),
    }


def interview_checks(session: InterviewSession, per_answer: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(per_answer) or 1
    times = [a["seconds_to_answer"] for a in per_answer if a["seconds_to_answer"] is not None]
    return {
        "answered": len(per_answer),
        "skipped": session.turns.filter(status=Turn.Status.SKIPPED).count(),
        "off_topic_answers": sum(a["off_topic"] for a in per_answer),
        "background_noise": sum(a.get("background", False) for a in per_answer),
        "follow_ups": sum(a["follow_up"] for a in per_answer),
        "avg_words": round(sum(a["words"] for a in per_answer) / n),
        "too_short_share": round(sum(a["too_short"] for a in per_answer) / n, 2),
        "rambling_share": round(sum(a["rambling"] for a in per_answer) / n, 2),
        "metrics_share": round(sum(a["has_metrics"] for a in per_answer) / n, 2),
        "avg_filler_rate": round(sum(a["filler_rate"] for a in per_answer) / n, 3),
        "hedges": sum(a["hedges"] for a in per_answer),
        "median_seconds_to_answer": round(statistics.median(times)) if times else None,
    }
