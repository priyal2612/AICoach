"""What the gateway asks of a model provider. Providers know nothing about tasks, budgets or usage records."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Protocol

from pydantic import BaseModel


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    characters: int = 0  # embeddings are priced per input character
    units: int = 0  # rerank search units; whole seconds of audio for speech to text
    audio_ms: int = 0  # speech to text: the audio's length (Sarvam bills per second)
    cost_usd: Decimal | None = None  # provider-reported (LiteLLM cost tracking); None -> the price table


@dataclass(frozen=True)
class ChatRequest:
    task: str
    model: str
    messages: list[dict[str, str]]
    schema_name: str
    json_schema: dict[str, Any]  # strict JSON schema of the output model
    effort: str | None = None
    max_output_tokens: int | None = None
    output_model: type[BaseModel] | None = field(default=None, compare=False)  # fakes only; real ones see the schema


@dataclass(frozen=True)
class ChatResult:
    content: str | None
    finish_reason: str  # stop | length | content_filter | tool_calls | ...
    refusal: str | None = None
    usage: Usage = Usage()


@dataclass(frozen=True)
class StreamPiece:
    """One piece of a streamed chat answer: text as the model writes it. The last pieces carry the finish reason and,
    when the provider reports it, the usage."""

    text: str = ""
    finish_reason: str | None = None
    usage: Usage | None = None


@dataclass(frozen=True)
class Transcription:
    text: str  # in English (speech-to-text translates)
    language: str | None = None  # the language detected in the audio (BCP-47), when the provider says


@dataclass(frozen=True)
class EmbedResult:
    vectors: list[list[float]]
    usage: Usage = Usage()


@dataclass(frozen=True)
class RerankResult:
    scores: list[float]  # one per document, same order
    usage: Usage = Usage()


@dataclass(frozen=True)
class BatchPoll:
    """A provider batch's state. When done, one result per custom id; None (or a missing id) means that request
    failed and is retried on its own."""

    done: bool
    results: dict[str, ChatResult | None] = field(default_factory=dict)


class ProviderError(Exception):
    """A provider call failed. `retryable` marks rate limits, timeouts and 5xx answers."""

    def __init__(self, message: str = "provider call failed", *, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


class Provider(Protocol):
    name: str

    def complete(self, request: ChatRequest) -> ChatResult: ...

    # Opens the stream at once (so opening errors can be retried) and returns its pieces; request.json_schema is {}.
    def stream(self, request: ChatRequest) -> Iterator[StreamPiece]: ...

    def embed(self, model: str, texts: list[str], dimensions: int) -> EmbedResult: ...

    def rerank(self, model: str, query: str, documents: list[str]) -> RerankResult: ...

    # Batch API (50% cheaper): a provider without one for a model says False and the items run one by one.
    def supports_batch(self, model: str) -> bool: ...

    def submit_batch(self, requests: list[tuple[str, ChatRequest]]) -> str: ...

    def poll_batch(self, batch_id: str) -> BatchPoll: ...


class SpeechProvider(Protocol):
    """Speech-to-text, text-to-speech and translation: the self-hosted speech service (CCR-028, English only: no
    translation) or Sarvam AI (CCR-024). Audio is a WAV file, 16-bit mono at `sample_rate` (calls: 8 kHz; the app's
    spoken answers: 24 kHz, AI-09); a rate the provider can't make is a non-retryable ProviderError. `voice` is a
    speaker name; the provider falls back to its default for one it doesn't know."""

    name: str

    def transcribe(self, model: str, audio: bytes, language: str | None,
                   mode: str = "translate") -> Transcription:
        """`mode` "translate": English text; "codemix": the speaker's language, English terms kept as spoken."""
        ...

    def synthesize(self, model: str, text: str, language: str, voice: str | None,
                   sample_rate: int = 8000) -> bytes: ...

    def synthesize_stream(self, model: str, text: str, language: str, voice: str | None,
                          sample_rate: int = 24000) -> Iterator[bytes]:
        """`text` (already in `language`) as raw 16-bit mono PCM pieces, yielded as the provider makes them."""
        ...

    def translate(self, model: str, text: str, source: str, target: str, voice: str | None) -> str: ...
