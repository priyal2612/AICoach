"""Applies the rules (policies.py) to a session's events. Deterministic; re-running gives the same flags."""

from __future__ import annotations

from django.db.models import Count, Sum

from ai_interview.models import InterviewSession, ProctoringEvent, ReviewFlag
from ai_interview.proctoring.policies import RULES


def evaluate(session: InterviewSession) -> list[ReviewFlag]:
    flags = []
    for rule in RULES:
        events = ProctoringEvent.objects.filter(session=session, kind__in=rule.kinds)
        totals = events.aggregate(n=Count("id"), ms=Sum("duration_ms"))
        hit = (rule.min_count and totals["n"] >= rule.min_count) or (
            rule.min_total_ms and (totals["ms"] or 0) >= rule.min_total_ms)
        if not hit:
            continue
        flag, _ = ReviewFlag.objects.update_or_create(
            session=session, rule=rule.name,
            defaults={"severity": "review", "summary": rule.summary,
                      "evidence": [str(pk) for pk in events.values_list("pk", flat=True)[:50]]})
        flags.append(flag)
    return flags
