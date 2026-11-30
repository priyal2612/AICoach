"""Builds the final report (in the background).

MCQ: deterministic scores alone.

Conversational (v2), in four steps - the model reviews and explains, code checks and scores:
    1. answer_review    one model call per answer: addressed?, correctness, depth, reasoning, structure, evidence,
                        clarity, points covered / missed, red flags, an evidence quote (verified), a stronger answer
    2. signals          fixed checks in code: length, numbers, filler words, hedging, I/we, timing, off-topic, skips
    3. report call      summary, strengths, improvements, practice topics, job-description coverage, recommendation
                        (it is given the reviews and checks; it can't set any score)
    4. scoring_service  dimension scores, overall and readiness computed from 1-3 (every adjustment listed)
"""

from __future__ import annotations

from typing import Any

from ai_interview import prompts
from ai_interview.evaluation import answer_review, scoring_service, signals
from ai_interview.evaluation.schemas import ReportOutV2
from ai_interview.models import InterviewSession, Turn
from ai_interview.repositories import live_turns
from ai_interview.tools.context_tools import candidate_context
from platform_core.llm import gateway as ai
from platform_core.security.actor import ActorRef

MIN_ANSWERS_FOR_CONFIDENCE = 3


def _answered(session: InterviewSession) -> list[Turn]:
    return list(live_turns(session).exclude(status__in=[Turn.Status.ASKED, Turn.Status.SKIPPED]).order_by("n"))


def build(actor: ActorRef, session: InterviewSession) -> dict[str, Any]:
    turns = _answered(session)
    if session.assessment_mode == InterviewSession.Mode.MCQ:
        return _mcq(turns)
    return _conversational(actor, session, turns)


def _conversational(actor: ActorRef, session: InterviewSession, turns: list[Turn]) -> dict[str, Any]:
    answers: list[dict[str, Any]] = []
    for i, t in enumerate(turns):
        checks = signals.answer_checks(t)
        skip = checks["off_topic"] or checks["background"]
        review = None if skip else answer_review.review(actor, session, t, turns[:i])
        answers.append({"turn": t, "checks": checks, "review": review.model_dump() if review else None})
    checks = signals.interview_checks(session, [a["checks"] for a in answers])
    checks["reviews_missing"] = sum(1 for a in answers if a["review"] is None and not a["checks"]["off_topic"]
                                    and not a["checks"]["background"])

    payload = {**candidate_context(session), "checks": checks,
               "answers": [{"n": a["turn"].n, "kind": a["turn"].kind, "topic": a["turn"].topic,
                            "question": a["turn"].question, "answer": a["turn"].answer[:1500],
                            "off_topic": a["checks"]["off_topic"], "review": a["review"]} for a in answers]}
    out = ai.generate(actor, prompts.REPORT, payload, ReportOutV2)
    coverage = [c.model_dump() for c in out.jd_coverage] if session.jd_text.strip() else []
    dimensions, overall, notes = scoring_service.conversational_scores(answers, checks, coverage)
    scorable = any(a["review"] for a in answers)
    if not scorable:  # nothing that was a real answer (off topic, background noise, failed reviews): no score
        notes.append("No score: none of the answers could be assessed as an answer to the question.")
    confidence = "low" if len(turns) < MIN_ANSWERS_FOR_CONFIDENCE or checks["reviews_missing"] else "normal"
    if len(turns) < MIN_ANSWERS_FOR_CONFIDENCE:
        notes.append(f"Low confidence: only {len(turns)} answer(s) - answer at least {MIN_ANSWERS_FOR_CONFIDENCE}"
                     " questions for a reliable report.")
    if checks["reviews_missing"]:
        notes.append(f"{checks['reviews_missing']} answer(s) couldn't be reviewed (AI unavailable) and are left out.")
    return {
        "rubric_version": "conversational-v2", "overall": overall if scorable else None,
        "dimensions": dimensions if scorable else {},
        "readiness": scoring_service.readiness(overall) if scorable else "Not enough to assess",
        "confidence": confidence if scorable else "low",
        "strengths": out.strengths, "improvements": out.improvements, "practice_topics": out.practice_topics,
        "summary": out.summary, "recommendation": out.recommendation, "jd_coverage": coverage,
        "checks": {**checks, "score_notes": notes},
        "per_question": [_question(a) for a in answers],
    }


def _question(a: dict[str, Any]) -> dict[str, Any]:
    t, r = a["turn"], a["review"]
    if a["checks"]["background"]:
        return {"n": t.n, "kind": t.kind, "topic": t.topic, "question": t.question, "answer": t.answer[:2000],
                "score": None, "comment": "Other voices were picked up here, not your answer - not counted.",
                "review": None, "checks": a["checks"]}
    score = 0.0 if a["checks"]["off_topic"] else (
        round(scoring_service._mean([r["correctness"], r["depth"], r["reasoning"], r["structure"], r["evidence"],
                                     r["clarity"]]), 1) if r else t.score)
    return {"n": t.n, "kind": t.kind, "topic": t.topic, "question": t.question, "answer": t.answer[:2000],
            "score": score, "comment": (r or {}).get("verdict") or ("Off topic - not an answer to the question."
                                                                     if a["checks"]["off_topic"] else ""),
            "review": r, "checks": a["checks"]}


def _mcq(turns: list[Turn]) -> dict[str, Any]:
    s = scoring_service.mcq_summary(turns)
    ranked = sorted(s["by_topic"].items(), key=lambda kv: kv[1])
    per_question = [{"n": t.n, "question": t.question, "options": t.options, "your_answer": t.answer_option,
                     "correct_index": (t.evaluation or {}).get("correct_index"),
                     "correct": (t.evaluation or {}).get("correct", False),
                     "explanation": (t.evaluation or {}).get("explanation", ""),
                     "timed_out": t.status == Turn.Status.TIMED_OUT} for t in turns]
    summary = f"You answered {s['correct']} of {s['answered']} questions correctly ({s['overall']:.0f}% of the points)"
    summary += f"; {s['timed_out']} ran out of time." if s["timed_out"] else "."
    return {
        "rubric_version": "mcq-v1", "overall": s["overall"], "dimensions": s["by_topic"],
        "readiness": scoring_service.readiness(s["overall"]),
        "strengths": [f"{k}: {v:.0f}% correct" for k, v in ranked[::-1][:2] if v >= 60],
        "improvements": [f"Revise {k} ({v:.0f}% correct)" for k, v in ranked[:3] if v < 70],
        "practice_topics": [k for k, v in ranked[:3] if v < 70],
        "summary": summary, "per_question": per_question}
