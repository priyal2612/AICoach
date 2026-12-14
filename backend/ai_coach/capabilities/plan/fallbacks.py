"""Fallback micro-tasks: when a step that needs someone else is blocked (no crit partner, shadowing fell through, the
referrer went quiet), the candidate still moves forward alone in 20-30 minutes. A fixed, reviewed catalog - no
model call - matched on what the blocked task is about."""

from __future__ import annotations

from typing import Any

# (keywords in the blocked task, micro-tasks: (title, minutes, how))
CATALOG: list[tuple[tuple[str, ...], list[tuple[str, int, str]]]] = [
    (("crit", "critique", "design review"), [
        ("Self-crit one of your screens with a written rubric", 25,
         "Score one screen 1-5 on clarity, hierarchy, consistency and accessibility; write one fix for each low "
         "score."),
        ("Record a 5-minute crit walkthrough of a public product", 20,
         "Pick a well-known app flow, narrate what works and what you'd change, then note two critique phrases to "
         "reuse."),
        ("Write the crit agenda you would run", 20,
         "Goal, the 3 questions you want answered, time boxes, and how you'll capture decisions."),
    ]),
    (("shadow", "interview", "hiring", "interviewer"), [
        ("Draft an interview scorecard for the role", 30,
         "4-5 competencies, what 'strong' and 'weak' sound like for each, and one question per competency."),
        ("Review a recorded design interview or portfolio talk", 25,
         "Watch a public portfolio review; note what the interviewer probed and how you would score it."),
        ("Write 5 behavioural questions you would ask a candidate", 20,
         "One each for ownership, collaboration, craft, conflict and growth, with a follow-up for each."),
    ]),
    (("mentor", "mentoring", "coach"), [
        ("Write a one-page mentoring plan for a junior designer", 30,
         "Their likely gaps, 3 monthly goals, how you'd give feedback, and how you'd know it worked."),
        ("Turn one past piece of feedback into a teaching note", 20,
         "What you learned, how you'd explain it to someone new, and one exercise that teaches it."),
    ]),
    (("stakeholder", "pushback", "alignment", "exec"), [
        ("Map the stakeholders of a past project", 25,
         "Who decided, who influenced, what each cared about, and where you'd have aligned earlier."),
        ("Script your answer to the hardest pushback you expect", 20,
         "State their concern back, your evidence, the trade-off you offer, and the decision you ask for."),
    ]),
    (("referral", "recommendation", "outreach", "coffee", "reach out", "network"), [
        ("Shortlist 5 people and write one personal line for each", 25,
         "Why them, what you have in common, and the one specific thing you'll ask."),
        ("Tighten your positioning brief to 3 sentences", 20,
         "Who you are, the proof you'll point to, and the role you're aiming for - the opener for every ask."),
    ]),
]
GENERIC = [
    ("Write a 200-word reflection on this week's goal", 20,
     "What you set out to show, what you have so far, and the smallest next proof you can make alone."),
    ("Rebuild one small piece of this week's proof", 30,
     "Pick the smallest part of the artifact and finish it to a shareable standard."),
]


def for_task(title: str, limit: int = 3) -> list[dict[str, Any]]:
    low = title.lower()
    for words, items in CATALOG:
        if any(w in low for w in words):
            chosen = items[:limit]
            break
    else:
        chosen = GENERIC[:limit]
    return [{"title": t, "minutes": m, "how": how} for t, m, how in chosen]
