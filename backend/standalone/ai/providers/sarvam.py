"""Sarvam AI over HTTP (CCR-024): speech-to-text (saaras, translate mode: English text from any Indian language),
text-to-speech (bulbul, a WAV: 8 kHz for telephony) and translation (mayura, English to the call's language).
The live interview's voice streams over Sarvam's text-to-speech WebSocket (synthesize_stream).

Adapted from konnectnxt-apis modules/voice_agent/services/sarvam_service.py. The gateway retries and records usage;
this adapter only talks HTTP. Requests and answers carry what the candidate said and what the agent says: nothing
from them is logged or put in an error (status codes and error classes only). The key is SARVAM_API_KEY (read with
getattr, so the adapter loads before the setting exists).
"""

from __future__ import annotations

import base64
import contextlib
import json
from collections.abc import Iterator
from typing import Any
from urllib.parse import urlencode

import requests
from django.conf import settings

from standalone.ai.providers.base import ProviderError, Transcription

BASE_URL = "https://api.sarvam.ai"
TTS_WS_URL = "wss://api.sarvam.ai/text-to-speech/ws"
# The streaming voice, as the Sarvam-only test bench runs it (sarvam_interview/): synthesis starts once 50 characters
# are buffered or on a flush (each call flushes at once), up to 500 characters a chunk; at most 500 per text message.
TTS_MIN_BUFFER, TTS_MAX_CHUNK, TTS_MAX_TEXT = 50, 500, 500
TIMEOUT_SECONDS = (5, 20)  # connect, read: a live call can't wait longer
MIN_AUDIO_BYTES = 1024  # a WAV with any speech in it is larger
SAMPLE_RATES = (8000, 16000, 22050, 24000)  # what bulbul makes; calls ask for 8 kHz (Plivo's mu-law stream)
_RETRYABLE_STATUS = {408, 409, 429, 500, 502, 503, 504}
FEMALE = ("simran", "ritu", "priya", "neha", "pooja", "kavya", "ishita", "shreya", "roopa", "tanya", "shruti",
          "suhani", "kavitha", "rupali")
MALE = ("aditya", "rahul", "rohan", "amit", "dev", "ratan", "varun", "manan", "sumit", "kabir", "aayan", "shubh",
        "ashutosh", "advait", "anand", "tarun", "sunny", "mani", "gokul", "vijay", "mohit", "rehan", "soham")
DEFAULT_VOICE = "simran"
# bulbul:v4-flash speaks with personas (<name>_<language>_<style>), not v3 names. Sarvam's own v3 -> v4 mapping
# (docs: text-to-speech best practices, read 3 Dec 2026): simran -> simran_enhi_customer, the closest starting persona.
V4_FROM_V3 = {"simran": "simran_enhi_customer", "shubh": "shubh_enhi_companion"}
DEFAULT_V4_VOICE = "simran_enhi_customer"


def _pace() -> float:
    return float(getattr(settings, "SARVAM_TTS_PACE", 1.0))


def _text_pieces(text: str, limit: int = TTS_MAX_TEXT) -> list[str]:
    """`text` in pieces of at most `limit` characters, cut at spaces."""
    pieces = []
    while len(text) > limit:
        cut = text.rfind(" ", 0, limit)
        cut = cut if cut > 0 else limit
        pieces.append(text[:cut])
        text = text[cut:].lstrip()
    return [*pieces, text] if text else pieces


def _pcm(data: bytes) -> bytes:
    """linear16 audio as raw PCM (a WAV header, if one comes, is dropped)."""
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        return data
    i = 12
    while i + 8 <= len(data):
        size = int.from_bytes(data[i + 4:i + 8], "little")
        if data[i:i + 4] == b"data":
            return data[i + 8:i + 8 + size] if size else data[i + 8:]
        i += 8 + size + (size & 1)
    return b""


def _ws_pieces(ws: Any) -> Iterator[bytes]:
    """The socket's audio as whole 16-bit samples, until Sarvam's completion event; the socket is closed after."""
    from websockets.exceptions import ConnectionClosed

    carry = b""
    try:
        while True:
            try:
                raw = ws.recv(timeout=TIMEOUT_SECONDS[1])
            except TimeoutError:
                raise ProviderError("sarvam text-to-speech: no audio in time", retryable=True) from None
            except ConnectionClosed:
                raise ProviderError("sarvam text-to-speech: closed early", retryable=True) from None
            try:
                m = json.loads(raw)
            except ValueError:
                continue
            kind, data = m.get("type"), m.get("data") or {}
            if kind == "audio" and data.get("audio"):
                pcm = carry + _pcm(base64.b64decode(data["audio"]))
                cut = len(pcm) - len(pcm) % 2
                carry = pcm[cut:]
                if cut:
                    yield pcm[:cut]
            elif kind == "event" and data.get("event_type") == "final":
                return
            elif kind == "error":
                code = data.get("code")
                raise ProviderError(f"sarvam text-to-speech: error {code}", retryable=code in _RETRYABLE_STATUS)
    finally:
        with contextlib.suppress(Exception):
            ws.close()


def voice_for(name: str | None, model: str = "bulbul:v3") -> str:
    """A bulbul speaker for `model`: `name` when that model has it, else its default. No name: SARVAM_SPEAKER.
    v4 (personas): a persona id passes through; a v3 name becomes its closest persona."""
    voice = (name or getattr(settings, "SPEECH_VOICE", "") or "").strip().lower()
    if not model.startswith("bulbul:v3"):
        return voice if "_" in voice else V4_FROM_V3.get(voice, DEFAULT_V4_VOICE)
    return voice if voice in FEMALE or voice in MALE else DEFAULT_VOICE


def is_male(voice: str) -> bool:
    return voice.split("_", 1)[0] in MALE  # v3 name or v4 persona (its first part is the name)


class SarvamSpeech:
    name = "sarvam"

    def __init__(self, api_key: str | None = None, session: Any = None) -> None:
        self._api_key, self._session = api_key, session

    @property
    def session(self) -> Any:
        if self._session is None:
            self._session = requests.Session()  # keeps connections open between a call's turns
        return self._session

    def _post(self, path: str, **kwargs: Any) -> Any:
        key = self._api_key if self._api_key is not None else getattr(settings, "SARVAM_API_KEY", "")
        if not key:
            raise ProviderError("SARVAM_API_KEY is not set")
        try:
            response = self.session.post(f"{BASE_URL}{path}", headers={"api-subscription-key": key},
                                         timeout=TIMEOUT_SECONDS, **kwargs)
        except requests.RequestException as exc:
            retryable = isinstance(exc, (requests.Timeout, requests.ConnectionError))
            raise ProviderError(f"sarvam {path}: {type(exc).__name__}", retryable=retryable) from None
        if response.status_code != 200:
            raise ProviderError(f"sarvam {path}: status {response.status_code}",
                                retryable=response.status_code in _RETRYABLE_STATUS)
        return response

    @staticmethod
    def _json(response: Any, path: str) -> dict[str, Any]:
        try:
            data = response.json()
        except ValueError:
            raise ProviderError(f"sarvam {path}: not JSON") from None
        return data if isinstance(data, dict) else {}

    def transcribe(self, model: str, audio: bytes, language: str | None,
                   mode: str = "translate") -> Transcription:
        # Translate mode detects the spoken language itself (as konnectnxt-apis runs it); `language` is the fallback.
        # Codemix keeps the speaker's language and writes English terms in English ("Django API"); it is told the
        # language, which is what makes it fast (about 0.25 s for a sentence).
        path = "/speech-to-text"
        form = {"model": model, "mode": mode}
        if mode != "translate" and language:
            form["language_code"] = language
        data = self._json(self._post(path, files={"file": ("speech.wav", audio, "audio/wav")}, data=form), path)
        return Transcription(text=str(data.get("transcript") or "").strip(),
                             language=data.get("language_code") or language)

    def synthesize(self, model: str, text: str, language: str, voice: str | None,
                   sample_rate: int = 8000) -> bytes:
        if sample_rate not in SAMPLE_RATES:
            raise ProviderError(f"sarvam text-to-speech: no sample rate {sample_rate}")
        response = self._post("/text-to-speech/stream", json={
            "text": text, "target_language_code": language, "speaker": voice_for(voice, model), "model": model,
            "pace": _pace(), "speech_sample_rate": sample_rate, "output_audio_codec": "wav",
            "enable_preprocessing": False})
        audio = response.content
        if not str(response.headers.get("content-type", "")).startswith("audio/") or len(audio) < MIN_AUDIO_BYTES:
            raise ProviderError("sarvam text-to-speech: no audio", retryable=True)
        return bytes(audio)

    def synthesize_stream(self, model: str, text: str, language: str, voice: str | None,
                          sample_rate: int = 16000) -> Iterator[bytes]:
        """Raw 16-bit PCM over Sarvam's streaming text-to-speech WebSocket (config: min_buffer_size 50,
        max_chunk_length 500, linear16), as it is made: first audio about 0.1 s after the text is sent (measured in
        sarvam_interview/, 7 Dec 2026), against ~0.5 s for the REST stream. Connecting and sending happen here, so a
        refused connection surfaces (and can be retried) before the first piece."""
        if sample_rate not in SAMPLE_RATES:
            raise ProviderError(f"sarvam text-to-speech: no sample rate {sample_rate}")
        key = self._api_key if self._api_key is not None else getattr(settings, "SARVAM_API_KEY", "")
        if not key:
            raise ProviderError("SARVAM_API_KEY is not set")
        from websockets.exceptions import InvalidStatus, WebSocketException
        from websockets.sync.client import connect

        ws = None
        try:
            ws = connect(f"{TTS_WS_URL}?{urlencode({'model': model, 'send_completion_event': 'true'})}",
                         additional_headers={"api-subscription-key": key}, open_timeout=TIMEOUT_SECONDS[0],
                         close_timeout=1, max_size=None)
            ws.send(json.dumps({"type": "config", "data": {
                "language_code": language, "speaker": voice_for(voice, model), "min_buffer_size": TTS_MIN_BUFFER,
                "max_chunk_length": TTS_MAX_CHUNK, "speech_sample_rate": str(sample_rate),
                "output_audio_codec": "linear16", "pace": _pace()}}))
            for piece in _text_pieces(text):
                ws.send(json.dumps({"type": "text", "data": {"text": piece}}))
            ws.send('{"type": "flush"}')
        except (OSError, TimeoutError, WebSocketException) as exc:
            if ws is not None:
                with contextlib.suppress(Exception):
                    ws.close()
            status = exc.response.status_code if isinstance(exc, InvalidStatus) else None
            raise ProviderError(f"sarvam text-to-speech: {type(exc).__name__}{f' {status}' if status else ''}",
                                retryable=status is None or status in _RETRYABLE_STATUS) from None
        return _ws_pieces(ws)

    def translate(self, model: str, text: str, source: str, target: str, voice: str | None) -> str:
        path = "/translate"
        data = self._json(self._post(path, json={
            "input": text, "source_language_code": source, "target_language_code": target,
            "speaker_gender": "Male" if is_male(voice_for(voice)) else "Female", "mode": "code-mixed",
            "model": model, "numerals_format": "international", "enable_preprocessing": True}), path)
        translated = str(data.get("translated_text") or "").strip()
        if not translated:
            raise ProviderError("sarvam translate: empty", retryable=True)
        return translated
