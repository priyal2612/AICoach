"""Where the time of each answer goes - saved on the answered turn (Turn.timings) and in the server log, never shown to
the candidate. `uv run python manage.py interview_timings` prints them as a table.

One spoken answer, in order (ms):

    browser.silence_ms        the pause the browser waits before treating the answer as finished (end of speech)
    browser.upload_ms         the browser sending the audio and getting the reply, less the server's time (network)
    stt_ms                    Sarvam speech to text
    turn_check_ms             "have they finished?" model call (0 when it wasn't needed)
    llm_evaluate_ms           the model evaluating the answer
    llm_question_ms           the model writing the next question (0 for a follow-up or an added question)
    llm_plan_ms               planning more topics, when the answer came before the background plan finished
    answer_ms                 the whole answer step on the server (the model calls above + saving, ~50-150 ms more)
    server_ms                 everything the server did for this answer
    next_tts_first_audio_ms   Sarvam starting the next question's voice (0-30 ms when it's a pre-recorded line)
    next_tts_total_ms         Sarvam finishing the next question's voice (it plays while it streams)
    browser.first_audio_ms    the browser getting the reply -> the next question's voice actually playing
    browser.total_wait_ms     the candidate stopping -> hearing the interviewer: what the candidate experiences

Typed answers have the server part only (llm_evaluate_ms, llm_question_ms, answer_ms).
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from django.db import transaction

_current: ContextVar[dict[str, int] | None] = ContextVar("ai_interview_timing", default=None)


@contextmanager
def collecting() -> Iterator[dict[str, int]]:
    """Collect step() times made inside the block (the graph run of one answer)."""
    found: dict[str, int] = {}
    token = _current.set(found)
    try:
        yield found
    finally:
        _current.reset(token)


@contextmanager
def step(name: str) -> Iterator[None]:
    started = time.perf_counter()
    try:
        yield
    finally:
        found = _current.get()
        if found is not None:
            found[name] = found.get(name, 0) + round((time.perf_counter() - started) * 1000)


def save(turn_id: Any, values: dict[str, Any], under: str | None = None) -> None:
    """Merge timings into Turn.timings (under a sub-key such as "browser")."""
    from ai_interview.models import Turn

    with transaction.atomic():
        turn = Turn.objects.select_for_update().filter(pk=turn_id).first()
        if turn is None:
            return
        timings = dict(turn.timings or {})
        if under:
            timings[under] = {**timings.get(under, {}), **values}
        else:
            timings.update(values)
        turn.timings = timings
        turn.save(update_fields=["timings"])
