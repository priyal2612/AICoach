"""The proctoring section of the candidate's own report: what was observed, and the flags raised for a person.

Every observed signal is listed - one switch away from the page included - with how often and for how long. That is
a record, not a verdict: only flags (policies.RULES) go to a human reviewer, and nothing here changes a score.
Built when the report is read, so signals that arrived after the report was written (the browser's last batch) are
included. Never part of ReportSummary (what other modules, such as the Coach, may read).
"""

from __future__ import annotations

from typing import Any

from django.db.models import Count, Max, Sum

from ai_interview.models import InterviewSession
from ai_interview.proctoring import consent, review_service

LABELS = {
    "tab_hidden": "Switched to another tab or minimised the window",
    "window_blur": "Switched to another window or app",
    "fullscreen_exit": "Left fullscreen",
    "paste": "Pasted text",
    "copy": "Copied text",
    "camera_off": "Camera off",
    "mic_muted": "Microphone muted",
    "no_face_visible": "No face visible in the camera",
    "multiple_faces": "More than one face in the camera",
    "looking_away": "Looked away from the screen",
    "phone_visible": "A phone in the camera",
    "book_visible": "A book or notes in the camera",
    "another_person": "Another person in the camera",
}
TIMED = {"tab_hidden", "window_blur", "camera_off", "mic_muted", "no_face_visible", "multiple_faces", "looking_away",
         "phone_visible", "book_visible", "another_person"}


def summary(session: InterviewSession) -> dict[str, Any] | None:
    """None when the session was not proctored (nothing was observed, so there is nothing to show)."""
    if not session.proctoring_enabled:
        return None
    rows = (session.proctoring_events.values("kind")
            .annotate(count=Count("id"), total_ms=Sum("duration_ms"), longest_ms=Max("duration_ms"))
            .order_by("kind"))
    signals = [{"kind": r["kind"], "label": LABELS.get(r["kind"], r["kind"]), "count": r["count"],
                "total_ms": (r["total_ms"] or 0) if r["kind"] in TIMED else None,
                "longest_ms": (r["longest_ms"] or 0) if r["kind"] in TIMED else None} for r in rows]
    away = [s for s in signals if s["kind"] in ("tab_hidden", "window_blur")]
    return {
        "consented": consent.active(session),
        "signals": signals,
        "times_away": sum(s["count"] for s in away),
        "time_away_ms": sum(s["total_ms"] or 0 for s in away),
        "flags": [review_service.flag_dict(f) for f in session.review_flags.order_by("created_at")],
        "note": "These are browser signals recorded with your consent. A flag only means a person will look at it; "
                "it is not a judgement and does not change your score.",
    }
