"""Where the time of each answer went (Turn.timings; definitions in ai_interview/timing.py).

    uv run python manage.py interview_timings                 # the latest interview
    uv run python manage.py interview_timings <session id>
    uv run python manage.py interview_timings --last 5        # the last 5 interviews, and their averages
"""

from __future__ import annotations

import statistics
from typing import Any

from django.core.management.base import BaseCommand, CommandParser

from ai_interview.models import InterviewSession, Turn

COLUMNS = [  # (header, key in Turn.timings; "browser.x" = from the browser)
    ("silence", "browser.silence_ms"), ("network", "browser.upload_ms"), ("stt", "stt_ms"),
    ("turn chk", "turn_check_ms"), ("llm eval", "llm_evaluate_ms"), ("llm q", "llm_question_ms"),
    ("llm plan", "llm_plan_ms"), ("answer", "answer_ms"), ("server", "server_ms"),
    ("tts 1st", "next.tts_first_audio_ms"), ("tts all", "next.tts_total_ms"),
    ("heard", "browser.first_audio_ms"), ("TOTAL WAIT", "browser.total_wait_ms"),
]


def _value(turn: Turn, nxt: Turn | None, key: str) -> int | None:
    if key.startswith("next."):  # the voice of the question that followed this answer is timed on that question
        return (nxt.timings or {}).get(key[5:]) if nxt else None
    group, _, name = key.rpartition(".")
    data: Any = (turn.timings or {}).get(group, {}) if group else (turn.timings or {})
    return data.get(name) if isinstance(data, dict) else None


class Command(BaseCommand):
    help = "Where the time of each answer went: browser, speech to text, model calls, voice (ms)."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("session", nargs="?", default="")
        parser.add_argument("--last", type=int, default=1)

    def handle(self, *args: Any, **opts: Any) -> None:
        sessions = ([InterviewSession.objects.get(pk=opts["session"])] if opts["session"] else
                    list(InterviewSession.objects.filter(turns__answered_at__isnull=False).distinct()
                         .order_by("-created_at")[: opts["last"]]))
        every: dict[str, list[int]] = {h: [] for h, _ in COLUMNS}
        for s in sessions:
            self.stdout.write(f"\n{s.role} - {s.interaction_channel} - {s.pk} ({s.created_at:%d %b %H:%M})")
            self.stdout.write("  Q  " + "".join(f"{h:>11}" for h, _ in COLUMNS))
            turns = list(s.turns.order_by("n"))
            for i, t in enumerate(turns):
                if not t.answered_at:
                    continue
                nxt = turns[i + 1] if i + 1 < len(turns) else None
                cells = []
                for h, key in COLUMNS:
                    v = _value(t, nxt, key)
                    if v is not None:
                        every[h].append(v)
                    cells.append(f"{'-' if v is None else v:>11}")
                self.stdout.write(f"  {t.n:<3}" + "".join(cells))
        self.stdout.write("\n  median " + "".join(
            f"{(round(statistics.median(v)) if v else '-'):>11}" for v in every.values()))
        self.stdout.write("\n  ms. silence/network/heard/TOTAL WAIT come from the browser (voice and video only); "
                          "tts = the next question's voice; '-' = not measured.")
