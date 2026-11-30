"""Sarvam AI over HTTP (CCR-024): speech-to-text (saaras, translate mode: English text from any Indian language),
text-to-speech (bulbul, a WAV: 8 kHz for telephony) and translation (mayura, English to the call's language).

Adapted from konnectnxt-apis modules/voice_agent/services/sarvam_service.py. The gateway retries and records usage;
this adapter only talks HTTP. Requests and answers carry what the candidate said and what the agent says: nothing
from them is logged or put in an error (status codes and error classes only). The key is SARVAM_API_KEY (read with
getattr, so the adapter loads before the setting exists).
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import requests
from django.conf import settings

from standalone.ai.providers.base import ProviderError, Transcription

BASE_URL = "https://api.sarvam.ai"
TIMEOUT_SECONDS = (5, 20)  # connect, read: a live call can't wait longer
MIN_AUDIO_BYTES = 1024  # a WAV with any speech in it is larger
SAMPLE_RATES = (8000, 16000, 22050, 24000)  # what bulbul makes; calls ask for 8 kHz (Plivo's mu-law stream)
_RETRYABLE_STATUS = {408, 409, 429, 500, 502, 503, 504}
FEMALE = ("simran", "ritu", "priya", "neha", "pooja", "kavya", "ishita", "shreya", "roopa", "tanya", "shruti",
          "suhani", "kavitha", "rupali")
MALE = ("aditya", "rahul", "rohan", "amit", "dev", "ratan", "varun", "manan", "sumit", "kabir", "aayan", "shubh",
        "ashutosh", "advait", "anand", "tarun", "sunny", "mani", "gokul", "vijay", "mohit", "rehan", "soham")
DEFAULT_VOICE = "simran"


def _even_pieces(response: Any) -> Iterator[bytes]:
    """The response body in pieces of whole 16-bit samples (an odd byte waits for the next piece)."""
    carry = b""
    try:
        for piece in response.iter_content(4096):
            piece = carry + piece
            cut = len(piece) - len(piece) % 2
            carry = piece[cut:]
            if cut:
                yield piece[:cut]
    except requests.RequestException as exc:
        raise ProviderError(f"sarvam text-to-speech stream: {type(exc).__name__}") from None
    finally:
        response.close()


def voice_for(name: str | None) -> str:
    """A bulbul speaker: `name` when Sarvam has it, else the default."""
    voice = (name or "").strip().lower()
    return voice if voice in FEMALE or voice in MALE else DEFAULT_VOICE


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
            "text": text, "target_language_code": language, "speaker": voice_for(voice), "model": model,
            "pace": 1.1, "speech_sample_rate": sample_rate, "output_audio_codec": "wav",
            "enable_preprocessing": False})
        audio = response.content
        if not str(response.headers.get("content-type", "")).startswith("audio/") or len(audio) < MIN_AUDIO_BYTES:
            raise ProviderError("sarvam text-to-speech: no audio", retryable=True)
        return bytes(audio)

    def synthesize_stream(self, model: str, text: str, language: str, voice: str | None,
                          sample_rate: int = 24000) -> Iterator[bytes]:
        """Raw 16-bit PCM as Sarvam streams it: the first audio comes in about 0.5 s, against 1.7 s for a whole
        sentence's WAV. The status is checked before the first piece, so a failure can still be retried."""
        if sample_rate not in SAMPLE_RATES:
            raise ProviderError(f"sarvam text-to-speech: no sample rate {sample_rate}")
        response = self._post("/text-to-speech/stream", stream=True, json={
            "text": text, "target_language_code": language, "speaker": voice_for(voice), "model": model,
            "pace": 1.1, "speech_sample_rate": sample_rate, "output_audio_codec": "linear16",
            "enable_preprocessing": False})
        return _even_pieces(response)

    def translate(self, model: str, text: str, source: str, target: str, voice: str | None) -> str:
        path = "/translate"
        data = self._json(self._post(path, json={
            "input": text, "source_language_code": source, "target_language_code": target,
            "speaker_gender": "Male" if voice_for(voice) in MALE else "Female", "mode": "code-mixed",
            "model": model, "numerals_format": "international", "enable_preprocessing": True}), path)
        translated = str(data.get("translated_text") or "").strip()
        if not translated:
            raise ProviderError("sarvam translate: empty", retryable=True)
        return translated
