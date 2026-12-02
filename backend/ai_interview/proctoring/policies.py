"""What optional proctoring may observe, and how signals become review flags.

Scope (explicit and narrow): browser and device signals only - the page was hidden, the window lost focus,
fullscreen was left, text was pasted or copied, the camera or microphone was switched off - and, for video interviews
the candidate consented to, what the candidate's own browser measured in the camera picture (MediaPipe, in the
browser; no image leaves it for this): how many faces are in frame, whether the head or eyes point well away from
the screen, and whether a phone, a book or a second person is in frame. Nothing else is collected.

Never: recognising who a face belongs to, or inferring honesty, emotion, personality, ability or suitability from
faces, voice, expressions or appearance. A flag only says "a person should look at this", with the raw events as
evidence; it never changes a score and is never shown as a verdict. Flags and events are deleted after the
retention period.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Rule:
    name: str
    kinds: tuple[str, ...]  # the ProctoringEvent kinds it counts
    min_count: int = 0  # flag when at least this many events...
    min_total_ms: int = 0  # ...or this much time in total
    summary: str = ""


RULES = (
    Rule("left_the_page", ("tab_hidden", "window_blur"), min_count=4, min_total_ms=60_000,
         summary="The interview page was hidden or out of focus several times or for a long time."),
    Rule("left_fullscreen", ("fullscreen_exit",), min_count=3, summary="Fullscreen was left several times."),
    Rule("clipboard_use", ("paste",), min_count=2, summary="Text was pasted into answers."),
    Rule("camera_off", ("camera_off", "no_face_visible"), min_total_ms=60_000,
         summary="The camera was off, or no one was in frame, for over a minute."),
    Rule("another_person", ("multiple_faces", "another_person"), min_count=2,
         summary="More than one face or person was in frame more than once."),
    # People look away to think; only a lot of it, or long stretches, is worth a look.
    Rule("looking_away", ("looking_away",), min_count=8, min_total_ms=90_000,
         summary="The candidate looked away from the screen often or for long stretches."),
    Rule("phone_in_view", ("phone_visible",), min_count=1, summary="A phone was seen in the camera."),
    # Two separate sightings: one long one is usually a bookshelf behind the candidate.
    Rule("book_in_view", ("book_visible",), min_count=2,
         summary="A book or notes came into the camera more than once."),
)
VIDEO_ONLY = {"camera_off", "no_face_visible", "multiple_faces", "looking_away", "phone_visible", "book_visible",
              "another_person"}
MAX_EVENTS_PER_SESSION = 2000
