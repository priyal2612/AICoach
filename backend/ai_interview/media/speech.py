"""Speech for voice and video interviews, through the AI gateway (Sarvam; the key never leaves the server).

The browser records one stretch of speech at a time (it detects pauses) and sends it as a WAV; the interviewer's
lines come back as WAV audio. When no speech provider is configured, speak() returns b"" and the page falls back to
the browser's own voice; transcription then isn't available.

The interviewer speaks English only, always with Sarvam's bulbul voice (SARVAM_TTS_MODEL, SARVAM_SPEAKER); the page
never substitutes the browser's voice. The candidate may answer in English or Hindi/Hinglish (session.language is
the speech-to-text language). PHRASES are the interviewer's fixed lines, voiced once per process and cached.
"""

from __future__ import annotations

import base64
import hashlib
import io
import itertools
import logging
import wave
from collections.abc import Iterator
from pathlib import Path

from django.conf import settings

from ai_interview.models import InterviewSession
from platform_core.llm import gateway as ai
from platform_core.security.actor import ActorRef

log = logging.getLogger("ai_interview")

SAMPLE_RATE = 24000
VOICE_LANGUAGE = "en-IN"  # the interviewer's language, whatever the candidate answers in
MAX_AUDIO_BYTES = 10 * 1024 * 1024  # about 5 minutes of 16 kHz mono speech

PHRASES: dict[str, str] = {
    "take_your_time": "Sure, take your time.",
    "repeat_offer": "Take your time. Would you like me to repeat the question?",
    "didnt_catch": "Sorry, I didn't catch that. Could you say it again?",
    "background": "It sounds like there are other voices around you. Please move somewhere quiet, then answer the "
                  "question when you're ready.",
    # said the moment the candidate finishes, while the answer is being evaluated (like "mm-hmm" in a real interview)
    "ack_1": "Okay.",
    "ack_2": "Got it.",
    "ack_3": "Alright.",
    "ack_4": "I see.",
    "closing": "That's all the questions I had. Thank you for your time - your feedback report will be ready in a "
               "moment.",
}
_voiced: dict[str, bytes] = {}

# The opening question, spoken the same way in every interview (the on-screen text names the role), so it is recorded
# once and played at once - no Sarvam call at Start.
OPENING = ("Hi, thanks for joining. Let's start with a quick introduction - could you tell me about yourself and the "
           "experience that's most relevant to this role?")


# ---- recorded fixed lines: made once per voice and wording, kept on disk (settings.VOICE_CACHE_DIR) ---------------
def fixed_lines() -> list[str]:
    return [OPENING, *PHRASES.values()]


def _recording(text: str) -> Path:
    key = f"{getattr(settings, 'SARVAM_TTS_MODEL', '')}|{getattr(settings, 'SPEECH_VOICE', '')}|{SAMPLE_RATE}|{text}"
    return Path(settings.VOICE_CACHE_DIR) / f"{hashlib.sha256(key.encode()).hexdigest()[:24]}.pcm"


def recorded(text: str) -> bytes | None:
    """The saved recording of a fixed line (raw PCM), or None."""
    path = _recording(text)
    return path.read_bytes() if text in fixed_lines() and path.exists() else None


def _synthesize(actor: ActorRef, text: str) -> bytes:
    for attempt in range(2):  # one retry: a missing line would otherwise leave the candidate in silence
        try:
            return b"".join(ai.text_to_speech_stream(actor, text, VOICE_LANGUAGE, None, SAMPLE_RATE))
        except ai.AIError:
            if attempt:
                raise
    return b""


def record(actor: ActorRef, text: str) -> bytes:
    """Make and save a fixed line's recording (b"" when there is no speech provider)."""
    pcm = _synthesize(actor, text)
    if pcm:
        path = _recording(text)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(pcm)
        tmp.replace(path)  # never a half-written recording
    return pcm


def prerecord() -> int:
    """Record the fixed lines that aren't saved yet (at API start-up). Returns how many were made."""
    made = 0
    for text in fixed_lines():
        if recorded(text) is None:
            try:
                made += bool(record(ActorRef.system("voice-recordings"), text))
            except ai.AIError:
                log.warning("could not pre-record a fixed line", exc_info=True)
    return made


def _pcm(actor: ActorRef, text: str) -> bytes:
    if text in fixed_lines():
        return recorded(text) or record(actor, text)
    return _synthesize(actor, text)


def transcribe(actor: ActorRef, session: InterviewSession, audio: bytes) -> str:
    """What the candidate said, in the language they answer in (English, or Hindi/Hinglish; codemix)."""
    return ai.speech_to_text_native(actor, audio, session.language).text.strip()


def speak(actor: ActorRef, session: InterviewSession, text: str) -> bytes:
    """`text` (English) as a WAV in the interviewer's voice, or b"" when no speech provider is configured."""
    pcm = _pcm(actor, text)
    if not pcm:
        return b""
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(pcm)
    return out.getvalue()


def stream(actor: ActorRef, session: InterviewSession, text: str) -> Iterator[bytes] | None:
    """`text` as raw 16-bit mono PCM pieces at SAMPLE_RATE, as Sarvam makes them (first audio in ~0.5 s instead of a
    whole WAV in ~2 s). The first piece is fetched here, so a failure surfaces before any response is sent; None when
    there is no speech provider. Fixed lines (the opening, the phrases) come from their saved recording at once."""
    if text in fixed_lines():
        pcm = _pcm(actor, text)
        return iter([pcm]) if pcm else None
    for attempt in range(2):
        pieces = ai.text_to_speech_stream(actor, text, VOICE_LANGUAGE, None, SAMPLE_RATE)
        try:
            first = next(pieces)
        except StopIteration:
            return None
        except ai.AIError:
            if attempt:
                raise
            continue
        return itertools.chain([first], pieces)
    return None


def phrase_text(session: InterviewSession, key: str) -> str:
    return PHRASES[key]


def phrase(actor: ActorRef, session: InterviewSession, key: str) -> bytes:
    if key not in _voiced:
        audio = speak(actor, session, PHRASES[key])
        if not audio:
            return b""
        _voiced[key] = audio
    return _voiced[key]


def line(actor: ActorRef, session: InterviewSession, text: str) -> dict[str, str]:
    """A line for the page to say now: the text, and its audio as base64 WAV ("" -> use the browser's voice)."""
    text = text.strip()
    if not text:
        return {"say": "", "say_audio": ""}
    try:
        audio = speak(actor, session, text)
    except ai.AIError:
        audio = b""
    return {"say": text, "say_audio": base64.b64encode(audio).decode() if audio else ""}
