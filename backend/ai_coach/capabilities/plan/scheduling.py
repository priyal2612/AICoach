"""Turning a model-written plan into weeks, deterministically: stages get week ranges ("Wk 1-3") from the weekly
hours, and each stage's tasks are placed week by week without going over the week's minutes."""

from __future__ import annotations

import math
from typing import Any

LEVERAGE = {"low": 0.3, "medium": 0.6, "high": 1.0}
NEEDS_OTHERS = ("crit", "critique", "shadow", "mentor", "interview", "hiring", "review with", "feedback from",
                "stakeholder", "referral", "coffee chat", "pair with")


def week_label(start: int, end: int) -> str:
    return f"Wk {start}" if start == end else f"Wk {start}\u2013{end}"


SHORT_PLAN_DAYS = 21  # a plan due within three weeks (an interview next week) is shown day by day, not "Wk 1"


def day_label(start: int, end: int) -> str:
    return f"Day {start}" if start == end else f"Day {start}\u2013{end}"


def days_for(minutes: list[int], hours_per_week: float) -> list[tuple[int, int]]:
    """The days each task takes, in order, at the daily share of the weekly hours: (first day, last day)."""
    daily = max(20.0, hours_per_week * 60 / 7)
    used, out = 0.0, []
    for m in minutes:
        start = int(used // daily) + 1
        used += max(0, m)
        out.append((start, max(start, int((used - 1) // daily) + 1)))
    return out


def tasks_for(step: dict[str, Any], hours: float) -> list[dict[str, Any]]:
    """The model's tasks for a stage, or - when it gave none - tasks made from its subtopics and milestone, sized
    to the stage's hours."""
    given = [t for t in step.get("tasks") or [] if t.get("title")]
    derived = not given
    if derived:
        subs = step.get("subtopics") or [step["title"]]
        proof_min = 90 if step["est_hours"] >= 4 else 45
        learn = max(30, int((step["est_hours"] * 60 - proof_min) / max(1, len(subs))))
        given = [{"title": s, "kind": "learn", "minutes": learn, "skills": step.get("skills", []),
                  "leverage": "medium"} for s in subs]
        given.append({"title": step["milestone"] or f"Show {step['title']}", "kind": "proof", "minutes": proof_min,
                      "skills": step.get("skills", []), "leverage": "high"})
    cap = 60 * 40 if derived else 240  # a model's task is one sitting-sized chunk; a derived one is the stage's time
    out = []
    for t in given:
        title = str(t["title"])[:200]
        kind = t.get("kind") if t.get("kind") in ("learn", "practice", "proof", "outreach", "drill") else "learn"
        needs = bool(t.get("needs_others")) or any(w in title.lower() for w in NEEDS_OTHERS)
        out.append({"title": title, "kind": kind, "minutes": int(min(cap, max(15, int(t.get("minutes") or 60)))),
                    "skills": list(t.get("skills") or step.get("skills") or [])[:5],
                    "leverage": t.get("leverage") if t.get("leverage") in LEVERAGE else
                    ("high" if kind == "proof" else "medium"),
                    "needs_others": needs, "artifact": str(t.get("artifact") or "")[:40]})
    return out


SPILL = 15  # minutes a week may run over rather than split off a tiny part


def place(steps: list[dict[str, Any]], hours_per_week: float) -> list[dict[str, Any]]:
    """Week numbers for every task, filling each week to its minutes: a task that crosses a week boundary is split
    into parts ("... (part 2)") so no week is left half empty. A stage's range is the weeks its tasks landed in.
    Returns the steps with week_start, week_end and tasks[].week set."""
    capacity = max(30, int(hours_per_week * 60))
    used = 0  # minutes placed so far, across the whole plan
    for step in steps:
        placed: list[dict[str, Any]] = []
        for t in step["tasks"]:
            parts: list[dict[str, Any]] = []
            left = t["minutes"]
            while left > 0:
                room = capacity - used % capacity
                take = left if left <= room + SPILL else room
                parts.append({**t, "minutes": take, "week": used // capacity + 1})
                used += take
                left -= take
            if len(parts) > 1:
                for n, part in enumerate(parts, start=1):
                    part["title"] = f"{t['title'][:188]} (part {n})"
            placed.extend(parts)
        step["tasks"] = placed
        week = used // capacity + 1
        step["week_start"] = placed[0]["week"] if placed else week
        step["week_end"] = placed[-1]["week"] if placed else week
    return steps


def weeks_needed(minutes: int, hours_per_week: float) -> int:
    return max(1, math.ceil(minutes / max(30, hours_per_week * 60)))
