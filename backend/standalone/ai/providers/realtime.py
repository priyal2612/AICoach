"""Realtime speech-to-text (async): the candidate's audio streamed in while they speak, text streamed back.

Sarvam's realtime WebSocket (wss://api.sarvam.ai/speech-to-text-realtime/ws): raw 16-bit mono PCM at 16 kHz sent as
base64 JSON frames (stream_type=fast); `transcript.partial` while they talk, `transcript.final` for each utterance
(in `mode`: transcribe for English, codemix for Hindi - Devanagari with English terms in Latin script). An optional
`prompt` (context) and `keyterms` (words to expect: technologies, companies) help accuracy.

Who ends an utterance (`endpointing`):
    vad     Sarvam's voice activity detection: speech_start / speech_end events after `silence_ms` of silence
            (threshold `vad_threshold`); the caller just streams all the audio. Measured (sarvam_interview/, 7 Dec
            2026): the final arrives 0.13-0.42 s after vad.speech_end.
    manual  the caller says speech_start / speech_end (the page's own pause detection). Measured (Phase 0): the
            final arrives 0.27-0.42 s after speech_end; connecting takes 0.11-0.3 s.

    stt = await open_realtime(model, language, mode, endpointing="vad", silence_ms=800, prompt=..., keyterms=[...])
    await stt.audio(pcm); ...                           # manual: speech_start() / speech_end() around each utterance
    async for event in stt.events(): ...                # speech_start | speech_end (vad) | partial | final | error
    await stt.close()

Nothing the candidate says is logged here (status codes and error codes only). Tests use FakeRealtime.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import logging
from collections.abc import AsyncIterator, Callable, Sequence
from dataclasses import dataclass
from typing import Any, Literal, Protocol
from urllib.parse import urlencode

from django.conf import settings

from standalone.ai.providers.base import ProviderError

log = logging.getLogger("standalone.ai.realtime")
URL = "wss://api.sarvam.ai/speech-to-text-realtime/ws"
SAMPLE_RATE = 16000
MAX_FRAME_BYTES = 16000  # 500 ms at 16 kHz: Sarvam's limit per frame on the fast stream
CONNECT_TIMEOUT_S = 5


@dataclass(frozen=True)
class RealtimeEvent:
    kind: Literal["speech_start", "speech_end", "partial", "final", "error", "closed"]
    text: str = ""
    utterance: int = 0
    code: str = ""
    fatal: bool = False


class RealtimeTranscriber(Protocol):
    audio_ms: int  # audio sent so far (what Sarvam bills)

    async def speech_start(self) -> None: ...

    async def audio(self, pcm: bytes) -> None: ...

    async def speech_end(self) -> None: ...

    async def ping(self) -> None: ...

    def events(self) -> AsyncIterator[RealtimeEvent]: ...

    async def close(self) -> None: ...


class SarvamRealtime:
    def __init__(self, ws: Any) -> None:
        self._ws = ws
        self.audio_ms = 0

    @classmethod
    async def open(cls, model: str, language: str, mode: str, endpointing: str = "manual", silence_ms: int = 800,
                   vad_threshold: float = 0.3, prompt: str = "", keyterms: Sequence[str] = ()) -> SarvamRealtime:
        import websockets

        key = getattr(settings, "SARVAM_API_KEY", "")
        if not key:
            raise ProviderError("sarvam realtime: no SARVAM_API_KEY")
        params: dict[str, Any] = {"model": model, "language_code": language, "mode": mode, "stream_type": "fast",
                                  "endpointing": endpointing, "encoding": "linear16", "sample_rate": SAMPLE_RATE}
        if endpointing == "vad":
            params.update(silence_duration_ms=silence_ms, threshold=vad_threshold)
        if prompt:
            params["prompt"] = prompt[:500]
        if keyterms:
            params["keyterms"] = json.dumps([t[:64] for t in keyterms][:50])
        query = urlencode(params)
        try:
            ws = await asyncio.wait_for(websockets.connect(f"{URL}?{query}", max_size=None,
                                                           additional_headers={"api-subscription-key": key}),
                                        CONNECT_TIMEOUT_S)
        except (OSError, TimeoutError, websockets.WebSocketException) as exc:
            raise ProviderError(f"sarvam realtime: could not connect ({type(exc).__name__})", retryable=True) from None
        return cls(ws)

    async def _send(self, message: dict[str, Any]) -> None:
        import websockets

        try:
            await self._ws.send(json.dumps(message))
        except websockets.ConnectionClosed:
            raise ProviderError("sarvam realtime: connection closed", retryable=True) from None

    async def speech_start(self) -> None:
        await self._send({"event": "speech_start"})

    async def audio(self, pcm: bytes) -> None:
        pcm = pcm[: len(pcm) - len(pcm) % 2]
        for i in range(0, len(pcm), MAX_FRAME_BYTES):
            piece = pcm[i:i + MAX_FRAME_BYTES]
            await self._send({"event": "audio_input", "audio": base64.b64encode(piece).decode()})
            self.audio_ms += len(piece) * 1000 // (2 * SAMPLE_RATE)

    async def speech_end(self) -> None:
        await self._send({"event": "speech_end"})

    async def ping(self) -> None:
        await self._send({"event": "ping"})

    async def events(self) -> AsyncIterator[RealtimeEvent]:
        import websockets

        try:
            async for raw in self._ws:
                try:
                    m = json.loads(raw)
                except ValueError:
                    continue
                event = m.get("event")
                if event == "vad.speech_start":
                    yield RealtimeEvent("speech_start", utterance=int(m.get("utterance_idx") or 0))
                elif event == "vad.speech_end":
                    yield RealtimeEvent("speech_end", utterance=int(m.get("utterance_idx") or 0))
                elif event == "transcript.partial":
                    yield RealtimeEvent("partial", str(m.get("text") or ""), int(m.get("utterance_idx") or 0))
                elif event == "transcript.final":
                    yield RealtimeEvent("final", str(m.get("text") or ""), int(m.get("utterance_idx") or 0))
                elif event == "error":
                    log.warning("sarvam realtime error code=%s fatal=%s", m.get("code"), m.get("is_fatal"))
                    yield RealtimeEvent("error", code=str(m.get("code") or "error"), fatal=bool(m.get("is_fatal")))
        except websockets.ConnectionClosed as exc:
            log.info("sarvam realtime closed code=%s", getattr(exc, "code", None))
        yield RealtimeEvent("closed")

    async def close(self) -> None:
        import websockets

        with contextlib.suppress(websockets.ConnectionClosed):  # already closed by Sarvam
            await self._ws.send(json.dumps({"event": "end"}))
        await self._ws.close()


class FakeRealtime:
    """Offline (tests): each utterance's final is FakeRealtime.TEXT (or what `script` gives), after one partial.
    endpointing="vad": any non-zero audio is speech, and `silence_ms` of all-zero audio after it ends the utterance."""

    TEXT = "I would design it with a REST API, a cache in front of the database and clear metrics."

    def __init__(self, script: Callable[[int], str] | None = None, endpointing: str = "manual",
                 silence_ms: int = 800) -> None:
        self.audio_ms = 0
        self._queue: asyncio.Queue[RealtimeEvent | None] = asyncio.Queue()
        self._utterance = 0
        self._speaking = False
        self._script = script
        self.endpointing, self.silence_ms = endpointing, silence_ms
        self._quiet_ms = 0

    async def speech_start(self) -> None:
        self._speaking = True

    async def audio(self, pcm: bytes) -> None:
        ms = len(pcm) * 1000 // (2 * SAMPLE_RATE)
        self.audio_ms += ms
        if self.endpointing != "vad":
            return
        if any(pcm):
            self._quiet_ms = 0
            if not self._speaking:
                self._speaking = True
                await self._queue.put(RealtimeEvent("speech_start", utterance=self._utterance))
        elif self._speaking:
            self._quiet_ms += ms
            if self._quiet_ms >= self.silence_ms:
                await self._queue.put(RealtimeEvent("speech_end", utterance=self._utterance))
                await self.speech_end()

    async def speech_end(self) -> None:
        if not self._speaking:
            return
        self._speaking = False
        text = self._script(self._utterance) if self._script else self.TEXT
        await self._queue.put(RealtimeEvent("partial", text.split(",")[0], self._utterance))
        await self._queue.put(RealtimeEvent("final", text, self._utterance))
        self._utterance += 1

    async def ping(self) -> None:
        return None

    async def events(self) -> AsyncIterator[RealtimeEvent]:
        while (event := await self._queue.get()) is not None:
            yield event
        yield RealtimeEvent("closed")

    async def close(self) -> None:
        await self._queue.put(None)


_override: Callable[[], RealtimeTranscriber] | None = None


def set_realtime(factory: Callable[[], RealtimeTranscriber] | None) -> None:
    """Tests: what open_realtime() returns (None: back to the configured provider)."""
    global _override
    _override = factory


async def open_realtime(model: str, language: str, mode: str, **options: Any) -> RealtimeTranscriber:
    """options: endpointing ("manual" | "vad"), silence_ms, vad_threshold, prompt, keyterms (SarvamRealtime.open)."""
    if _override is not None:
        return _override()
    from standalone.ai import providers

    if providers.get_speech().name == "fake":
        return FakeRealtime(endpointing=options.get("endpointing", "manual"), silence_ms=options.get("silence_ms", 800))
    return await SarvamRealtime.open(model, language, mode, **options)
