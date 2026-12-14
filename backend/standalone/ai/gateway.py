"""The AI gateway behind standalone.ai.public: a compact copy of knxt.ai.gateway.

Route the task (routes.toml), take its registered prompt, redact contact details and wrap the input as untrusted
data, call the provider with a strict JSON schema (retrying rate limits, timeouts and 5xx), fall back once on a
refusal, repair an invalid answer once, validate, and write a UsageRecord for every call - failed ones included.
Not copied: daily budgets, the guest kill-switch, embeddings, rerank and the Batch API (the coach uses none of them).

Call it outside transaction.atomic(): a model call holds no locks, and a caller's rollback would take the usage
rows with it.
"""

from __future__ import annotations

import io
import json
import logging
import math
import random
import time
import wave
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any

from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from pydantic import BaseModel, ValidationError

from standalone.ai import pricing, providers, redaction, registry, routing, schemas
from standalone.ai.errors import AIOutputInvalid, AIRefused, AIUnavailable
from standalone.ai.providers import realtime
from standalone.ai.providers.base import ChatRequest, ChatResult, ProviderError, StreamPiece, Usage
from standalone.contracts import ActorRef, Transcript
from standalone.core.errors import KnxtError

log = logging.getLogger(__name__)

ANSWER_FORMAT = "Answer with one JSON object that matches the response schema exactly."
REPAIR = ("Your previous answer did not match the response schema ({problem}). Answer again with one JSON object "
          "that matches the schema exactly.")
RETRIES = 3
SPEECH_TRIES = 2
BACKOFF_SECONDS = 0.5
CONVERSATION_LANGUAGE = "en-IN"
CHAT_ROLES = {"system", "user", "assistant"}
def _speech_models() -> dict[str, str]:
    """The Sarvam models, from settings (SARVAM_STT_MODEL, SARVAM_TTS_MODEL, SARVAM_TRANSLATE_MODEL)."""
    return {"stt": f"sarvam/{getattr(settings, 'SARVAM_STT_MODEL', 'saaras:v4')}",
            "tts": f"sarvam/{getattr(settings, 'SARVAM_TTS_MODEL', 'bulbul:v4-flash')}",
            "translate": f"sarvam/{getattr(settings, 'SARVAM_TRANSLATE_MODEL', 'mayura:v1')}"}
_sleep = time.sleep
usage_log = logging.getLogger("standalone.ai.usage")
_REF: ContextVar[str] = ContextVar("ai_usage_ref", default="")
_TOOL: ContextVar[tuple[str, str]] = ContextVar("ai_usage_tool", default=("", ""))  # (module, tool run id)


@contextmanager
def usage_ref(ref: str) -> Iterator[None]:
    """Tag the AI calls made inside the block (UsageRecord.ref and the usage log), e.g. "interview:<id>"."""
    token = _REF.set(ref[:80])
    try:
        yield
    finally:
        _REF.reset(token)


def current_ref() -> str:
    return _REF.get()


@contextmanager
def usage_tool(module: str, run_id: str) -> Iterator[None]:
    """Tag the AI calls made inside the block with the AI career tool (module) and the tool run they belong to."""
    token = _TOOL.set((module[:40], run_id[:40]))
    try:
        yield
    finally:
        _TOOL.reset(token)


def current_tool() -> tuple[str, str]:
    return _TOOL.get()


# --------------------------------------------------------------------------- public operations
def generate[T: BaseModel](actor: ActorRef, task: str, input: dict, output_model: type[T]) -> T:
    if not (isinstance(output_model, type) and issubclass(output_model, BaseModel)):
        raise TypeError("output_model must be a pydantic BaseModel subclass")
    route = routing.route_for(task)
    prompt = registry.get(task, route.prompt_version)  # UnknownTask when nothing is registered
    if output_model is not prompt.output_model:
        raise TypeError(f"{task} answers with {prompt.output_model.__name__}, not {output_model.__name__}")
    request = ChatRequest(
        task=task, model=route.model, messages=_messages(prompt.template, input),
        schema_name=schemas.schema_name(output_model), json_schema=schemas.strict_schema(output_model),
        effort=route.effort, max_output_tokens=route.max_output_tokens, output_model=output_model)
    with Ledger(actor, "generate", task, prompt.version) as ledger:
        result = ledger.chat(request)
        if _refused(result) and route.fallback_model:
            request = replace(request, model=route.fallback_model)
            result = ledger.chat(request)
        problem = None if _refused(result) else _problem(result, output_model)
        if problem:  # one repair retry: the same model sees its answer and what was wrong with it
            result = ledger.chat(replace(request, messages=[
                *request.messages, {"role": "assistant", "content": result.content or ""},
                {"role": "user", "content": REPAIR.format(problem=problem)}]))
        if _refused(result):
            raise AIRefused()
        return parse(result, output_model)


def stream_chat(actor: ActorRef, task: str, messages: list[dict[str, str]]) -> Iterator[str]:
    if not registry.TASK_NAME.match(task):
        raise ValueError(f"task names are snake_case, got {task!r}")
    route = routing.route_for(task)
    request = ChatRequest(task=task, model=route.model, messages=_chat(messages), schema_name="", json_schema={},
                          effort=route.effort, max_output_tokens=route.max_output_tokens)
    ledger = Ledger(actor, "stream", task)
    try:
        pieces: Iterator[StreamPiece] = ledger.attempt(request.model, lambda p: p.stream(request))
    except BaseException as exc:
        ledger.close(exc)
        raise
    return _relay(ledger, request, pieces)


def speech_to_text(actor: ActorRef, audio: bytes, language: str | None = None) -> Transcript:
    if not audio:
        return Transcript(text="", language=language)
    model = _speech_models()["stt"]
    with Ledger(actor, "speech", "speech_to_text") as ledger:
        heard = ledger.attempt(model, lambda p: p.transcribe(_bare(model), audio, language), providers.get_speech(),
                               SPEECH_TRIES)
        ledger.add_usage(model, Usage(units=audio_seconds(audio), audio_ms=audio_ms(audio)))
    return Transcript(text=heard.text, language=heard.language or language)


def text_to_speech(actor: ActorRef, text: str, language: str, voice: str | None = None,
                   sample_rate: int = 8000) -> bytes:
    text = text.strip()
    if not text:
        return b""
    speech = providers.get_speech()
    with Ledger(actor, "speech", "text_to_speech") as ledger:
        spoken = text
        if not language.lower().startswith("en"):  # the conversation is written in English
            model = _speech_models()["translate"]
            spoken = ledger.attempt(model, lambda p: p.translate(
                _bare(model), text, CONVERSATION_LANGUAGE, language, voice), speech, SPEECH_TRIES)
            ledger.add_usage(model, Usage(characters=len(text)))
        model = _speech_models()["tts"]
        audio: bytes = ledger.attempt(
            model, lambda p: p.synthesize(_bare(model), spoken, language, voice, sample_rate), speech, SPEECH_TRIES)
        ledger.add_usage(model, Usage(characters=len(spoken)))
    return audio


def stt_mode(language: str) -> str:
    """The live interview's transcript mode: plain transcription for English, codemix for Hindi/Hinglish (Devanagari,
    with English terms in Latin script)."""
    return "transcribe" if (language or "en").lower().startswith("en") else "codemix"


def speech_to_text_native(actor: ActorRef, audio: bytes, language: str) -> Transcript:
    """What was said, in the language it was said in (English terms kept as spoken): the live interview."""
    if not audio:
        return Transcript(text="", language=language)
    model = _speech_models()["stt"]
    with Ledger(actor, "speech", "speech_to_text") as ledger:
        heard = ledger.attempt(model, lambda p: p.transcribe(_bare(model), audio, language, stt_mode(language)),
                               providers.get_speech(), SPEECH_TRIES)
        ledger.add_usage(model, Usage(units=audio_seconds(audio), audio_ms=audio_ms(audio)))
    return Transcript(text=heard.text, language=heard.language or language)


def text_to_speech_stream(actor: ActorRef, text: str, language: str, voice: str | None = None,
                          sample_rate: int = 16000) -> Iterator[bytes]:
    """`text`, already written in `language` (no translation), as raw 16-bit mono PCM pieces as they are made. The
    request is opened (and retried) on the first next(); usage is written when the stream ends or is closed."""
    text = text.strip()
    if not text:
        return
    model = _speech_models()["tts"]
    with Ledger(actor, "speech", "text_to_speech") as ledger:
        pieces: Iterator[bytes] = ledger.attempt(
            model, lambda p: p.synthesize_stream(_bare(model), text, language, voice, sample_rate),
            providers.get_speech(), SPEECH_TRIES)
        ledger.add_usage(model, Usage(characters=len(text)))
        try:
            yield from pieces
        except ProviderError as exc:
            raise AIUnavailable() from exc


def usage_summary(ref: str) -> dict[str, Any]:
    """What the calls tagged `ref` used and cost: the language model, speech to text, text to speech, translation."""
    from standalone.models import UsageRecord

    parts = {"llm": "Language model", "speech_to_text": "Speech to text", "text_to_speech": "Text to speech",
             "translate": "Translation"}
    out: dict[str, dict[str, Any]] = {k: {"label": v, "calls": 0, "input_tokens": 0, "output_tokens": 0,
                                          "characters": 0, "audio_seconds": 0, "cost_inr": Decimal(0),
                                          "cost_usd": Decimal(0), "models": set()} for k, v in parts.items()}
    for r in UsageRecord.objects.filter(ref=ref) if ref else []:
        name = r.model.split("/", 1)[-1]
        part = out["speech_to_text" if name.startswith("saaras") else "text_to_speech" if name.startswith("bulbul")
                   else "translate" if name.startswith("mayura") else "llm"]
        part["calls"] += 1
        part["input_tokens"] += r.input_tokens
        part["output_tokens"] += r.output_tokens
        part["characters"] += r.characters
        part["audio_seconds"] += pricing.billed_seconds(r.audio_ms)
        part["cost_inr"] += r.cost_inr
        part["cost_usd"] += r.cost_usd
        part["models"].add(r.model)
    used = {k: {**v, "models": sorted(v["models"]), "cost_inr": float(round(v["cost_inr"], 2)),
                "cost_usd": float(round(v["cost_usd"], 4))} for k, v in out.items() if v["calls"]}
    return {"ref": ref, "parts": used, "calls": sum(v["calls"] for v in used.values()),
            "cost_inr": round(sum(v["cost_inr"] for v in used.values()), 2),
            "cost_usd": round(sum(v["cost_usd"] for v in used.values()), 4),
            "sarvam_plan": pricing.plan(), "usd_inr": float(pricing.usd_inr()), "gst": "excluded"}


# --------------------------------------------------------------------------- helpers
def _bare(model: str) -> str:
    return model.split("/", 1)[1]


def audio_ms(audio: bytes) -> int:
    """Milliseconds of audio in a WAV file; raw bytes count as 8 kHz 16-bit mono."""
    try:
        with wave.open(io.BytesIO(audio), "rb") as wav:
            return int(wav.getnframes() * 1000 / (wav.getframerate() or 8000))
    except (wave.Error, EOFError):
        return int(len(audio) * 1000 / 16000)


def audio_seconds(audio: bytes) -> int:
    """Whole seconds of audio in a WAV file (rounded up); raw bytes count as 8 kHz 16-bit mono."""
    try:
        with wave.open(io.BytesIO(audio), "rb") as wav:
            seconds = wav.getnframes() / (wav.getframerate() or 8000)
    except (wave.Error, EOFError):
        seconds = len(audio) / 16000
    return max(1, math.ceil(seconds))


def _messages(template: str, input: dict) -> list[dict[str, str]]:
    data = json.dumps(redaction.redact_data(input), cls=DjangoJSONEncoder, ensure_ascii=False, sort_keys=True)
    return [{"role": "system", "content": f"{template}\n\n{ANSWER_FORMAT}"},
            {"role": "user", "content": redaction.wrap(data)}]


def _chat(messages: list[dict[str, str]]) -> list[dict[str, str]]:
    if not messages:
        raise ValueError("stream_chat needs at least one message")
    chat = []
    for message in messages:
        role, content = message.get("role"), message.get("content")
        if role not in CHAT_ROLES or not isinstance(content, str):
            raise ValueError('messages are {"role": "system" | "user" | "assistant", "content": str}')
        chat.append({"role": role, "content": redaction.redact(content)})
    return chat


def _relay(ledger: Ledger, request: ChatRequest, pieces: Iterator[StreamPiece]) -> Iterator[str]:
    written: list[str] = []
    usage, finish = None, ""
    failure: BaseException | None = None
    try:
        for piece in pieces:
            usage, finish = piece.usage or usage, piece.finish_reason or finish
            if piece.text:
                written.append(piece.text)
                yield piece.text
        if finish == "content_filter":
            raise AIRefused()
    except GeneratorExit:
        raise
    except ProviderError as exc:
        failure = AIUnavailable()
        raise failure from exc
    except BaseException as exc:
        failure = exc
        raise
    finally:
        prompt = sum(len(m["content"]) for m in request.messages)
        ledger.add_usage(request.model, usage or Usage(input_tokens=math.ceil(prompt / 4),
                                                       output_tokens=math.ceil(len("".join(written)) / 4)))
        ledger.close(failure)


def _refused(result: ChatResult) -> bool:
    return bool(result.refusal) or result.finish_reason == "content_filter"


def _problem(result: ChatResult, output_model: type[BaseModel]) -> str | None:
    """What a repair retry can fix: an empty answer or one that fails validation (not a cut-off one)."""
    if result.finish_reason != "stop":
        return None
    if not result.content:
        return "the answer was empty"
    try:
        output_model.model_validate_json(result.content)
    except ValidationError as exc:  # locations and messages only: never the input values
        return "; ".join(f"{'.'.join(map(str, e['loc'])) or 'answer'}: {e['msg']}"
                         for e in exc.errors(include_input=False, include_url=False)[:10])
    return None


def parse[T: BaseModel](result: ChatResult, output_model: type[T]) -> T:
    if result.finish_reason == "length":
        raise AIOutputInvalid("The answer was cut off before it was complete.", reason="truncated")
    if result.finish_reason != "stop":
        raise AIOutputInvalid("The answer ended unexpectedly.", reason="finish_reason")
    if not result.content:
        raise AIOutputInvalid("The answer was empty.", reason="empty")
    try:
        return output_model.model_validate_json(result.content)
    except ValidationError:
        raise AIOutputInvalid("The answer did not match the expected shape.", reason="schema") from None


# --------------------------------------------------------------------------- usage
@dataclass
class Entry:
    model: str
    provider: str
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: Decimal = Decimal(0)
    cost_inr: Decimal = Decimal(0)
    characters: int = 0  # text to speech and translation
    audio_ms: int = 0  # speech to text
    latency_ms: int = 0
    attempts: int = 0


class Ledger:
    """Collects one gateway call's provider calls (one Entry per model) and writes them as UsageRecords."""

    def __init__(self, actor: ActorRef, kind: str, task: str, prompt_version: str = "") -> None:
        self.actor, self.kind, self.task, self.prompt_version = actor, kind, task, prompt_version
        self.ref = current_ref()
        self.module, self.run_id = current_tool()
        self.entries: dict[str, Entry] = {}

    def __enter__(self) -> Ledger:
        return self

    def __exit__(self, exc_type: Any, exc: BaseException | None, tb: Any) -> None:
        self.close(exc)

    def close(self, exc: BaseException | None = None) -> None:
        from standalone.models import UsageRecord

        outcome, code = "ok", ""
        if exc is not None:
            outcome = {"AIRefused": "refused", "AIOutputInvalid": "invalid"}.get(type(exc).__name__, "unavailable")
            code = exc.code if isinstance(exc, KnxtError) else "error"
        user_id = self.actor.id if self.actor.is_user else None
        UsageRecord.objects.bulk_create([UsageRecord(
            user_id=user_id, actor_kind=self.actor.kind, kind=self.kind,
            task=self.task, prompt_version=self.prompt_version, model=e.model, provider=e.provider,
            input_tokens=e.input_tokens, output_tokens=e.output_tokens, characters=e.characters,
            audio_ms=e.audio_ms, cost_usd=e.cost_usd, cost_inr=e.cost_inr, ref=self.ref,
            module=self.module, tool_run=self.run_id, latency_ms=e.latency_ms, attempts=e.attempts,
            outcome=outcome, error_code=code)
            for e in self.entries.values()])
        for e in self.entries.values():  # one line per provider call: never what was said or written
            usage_log.info("ai usage", extra={
                "task": self.task, "kind": self.kind, "model": e.model, "provider": e.provider, "outcome": outcome,
                "error_code": code, "latency_ms": e.latency_ms, "attempts": e.attempts,
                "input_tokens": e.input_tokens, "output_tokens": e.output_tokens, "characters": e.characters,
                "audio_ms": e.audio_ms, "cost_inr": f"{e.cost_inr:.4f}", "cost_usd": f"{e.cost_usd:.6f}",
                "ref": self.ref, "tool": self.module, "tool_run": self.run_id, "user_id": str(user_id or ""),
                "plan": pricing.plan() if e.model.startswith("sarvam/") else ""})

    def chat(self, request: ChatRequest) -> ChatResult:
        result: ChatResult = self.attempt(request.model, lambda p: p.complete(request))
        self.add_usage(request.model, result.usage)
        return result

    def attempt(self, model: str, fn: Callable[[Any], Any], provider: Any = None, tries: int = RETRIES) -> Any:
        """`fn(provider)`, retried with backoff on retryable provider errors; AIUnavailable when it keeps failing."""
        provider = provider or providers.get_provider()
        entry = self.entries.setdefault(model, Entry(model=model, provider=provider.name))
        for attempt in range(1, tries + 1):
            started = time.monotonic()
            entry.attempts += 1
            try:
                return fn(provider)
            except Exception as exc:
                if isinstance(exc, ProviderError) and exc.retryable and attempt < tries:
                    _sleep(BACKOFF_SECONDS * 2 ** (attempt - 1) * (1 + random.random() / 4))  # noqa: S311
                    continue
                log.warning("ai provider call failed", extra={"task": self.task, "model": model,
                                                              "error": type(exc).__name__, "attempts": attempt})
                raise AIUnavailable() from exc
            finally:
                entry.latency_ms += int((time.monotonic() - started) * 1000)
        raise AIUnavailable()

    def add_usage(self, model: str, usage: Usage) -> None:
        entry = self.entries[model]
        entry.input_tokens += usage.input_tokens
        entry.output_tokens += usage.output_tokens
        entry.characters += usage.characters
        entry.audio_ms += usage.audio_ms
        inr = pricing.sarvam_inr(model, usage.characters, usage.audio_ms)
        if inr is not None:  # Sarvam: priced in rupees
            entry.cost_inr += inr
            entry.cost_usd += pricing.to_usd(inr)
            return
        usd = usage.cost_usd
        if not usd and entry.provider == "litellm":  # streams, or a model LiteLLM can't price yet
            usd = pricing.llm_usd(model, usage.input_tokens, usage.output_tokens)
        usd = usd or Decimal(0)
        entry.cost_usd += usd
        entry.cost_inr += pricing.to_inr(usd)


# --------------------------------------------------------------------------- realtime speech to text (async)
def realtime_stt_model() -> str:
    """saaras:v4 by default: true code-mixed text (Phase 0: "Django में एक REST API", not "जैंगो में ...")."""
    return f"sarvam/{getattr(settings, 'SARVAM_STT_REALTIME_MODEL', 'saaras:v4')}"


def realtime_endpointing() -> str:
    """"vad" (Sarvam decides when an utterance ends) or "manual" (the caller does): SARVAM_STT_ENDPOINTING."""
    return "manual" if getattr(settings, "SARVAM_STT_ENDPOINTING", "vad") == "manual" else "vad"


async def speech_to_text_realtime(actor: ActorRef, language: str, prompt: str = "",
                                  keyterms: Sequence[str] = ()) -> realtime.RealtimeTranscriber:
    """A realtime transcriber for one listening session (providers/realtime.py): finals in `language` (stt_mode),
    utterances ended by Sarvam's VAD or by the caller (realtime_endpointing). `prompt` and `keyterms` help it with
    the interview's subject and words. AIUnavailable when it can't connect - the caller falls back to uploading the
    audio. Record what it used with record_realtime_usage() when the session ends."""
    try:
        return await realtime.open_realtime(
            _bare(realtime_stt_model()), language, stt_mode(language), endpointing=realtime_endpointing(),
            silence_ms=int(getattr(settings, "SARVAM_VAD_SILENCE_MS", 800)),
            vad_threshold=float(getattr(settings, "SARVAM_VAD_THRESHOLD", 0.3)), prompt=prompt, keyterms=keyterms)
    except ProviderError:
        log.warning("realtime speech to text unavailable", exc_info=True)
        raise AIUnavailable() from None


def record_realtime_usage(actor: ActorRef, audio_ms: int) -> None:
    """The streamed audio of one listening session as a speech-to-text usage record (Sarvam bills per second)."""
    if audio_ms <= 0:
        return
    model = realtime_stt_model()
    with Ledger(actor, "speech", "speech_to_text_realtime") as ledger:
        ledger.entries.setdefault(model, Entry(model=model, provider=providers.get_speech().name))
        ledger.add_usage(model, Usage(units=-(-audio_ms // 1000), audio_ms=audio_ms))
