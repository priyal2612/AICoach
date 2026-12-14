"""AI gateway: every model call goes through here. Same names and signatures as knxt.ai.public, so the coach calls
this module standalone and knxt.ai.public inside KonnectNXT without a code change.

Errors are typed KnxtErrors (standalone.ai.errors): ai_refused (422), ai_output_invalid (502), ai_unavailable (503).
Call these outside transaction.atomic(); every provider call writes a UsageRecord.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from contextlib import AbstractContextManager
from typing import Any

from pydantic import BaseModel

from standalone.ai import gateway, registry, tool_runs
from standalone.contracts import ActorRef, Transcript

__all__ = [
    "generate",
    "record_tool_run",
    "register_prompt",
    "speech_to_text",
    "speech_to_text_native",
    "stream_chat",
    "text_to_speech",
    "text_to_speech_stream",
    "tool_history",
    "usage_ref",
    "usage_summary",
    "usage_tool",
]


def generate[T: BaseModel](actor: ActorRef, task: str, input: dict, output_model: type[T]) -> T:
    """Run a registered task and return a schema-valid `output_model`."""
    return gateway.generate(actor, task, input, output_model)


def register_prompt(task: str, version: str, template: str, output_model: type[BaseModel]) -> None:
    """Called from each app's prompts.py at startup (no actor).

    `template` is the system instructions (the input always travels separately, as untrusted data). Versions look
    like v1, v1.1, v2 and never change once registered; the newest runs unless routes.toml pins `prompt_version`.
    """
    registry.register(task, version, template, output_model)


def stream_chat(actor: ActorRef, task: str, messages: list[dict[str, str]]) -> Iterator[str]:
    """One conversation turn, streamed: the text pieces in order. `messages` is the whole conversation, instructions
    first. Emails and phone numbers are redacted before sending."""
    return gateway.stream_chat(actor, task, messages)


def speech_to_text(actor: ActorRef, audio: bytes, language: str | None = None) -> Transcript:
    """What was said in `audio` (a WAV file), in English, with the language it heard."""
    return gateway.speech_to_text(actor, audio, language)


def text_to_speech(actor: ActorRef, text: str, language: str, voice: str | None = None,
                   sample_rate: int = 8000) -> bytes:
    """`text` (English) spoken in `language` (BCP-47): a WAV file, 16-bit mono PCM at `sample_rate`."""
    return gateway.text_to_speech(actor, text, language, voice, sample_rate)


# The two below are additions of the coach's live interview: knxt.ai.public has neither yet (a CCR when the coach
# moves in; shared.platform.ai falls back to the two calls above there).
def speech_to_text_native(actor: ActorRef, audio: bytes, language: str) -> Transcript:
    """What was said in `audio` (a WAV), in `language` itself, English terms kept as spoken (Sarvam codemix)."""
    return gateway.speech_to_text_native(actor, audio, language)


def text_to_speech_stream(actor: ActorRef, text: str, language: str, voice: str | None = None,
                          sample_rate: int = 16000) -> Iterator[bytes]:
    """`text`, already in `language`, as raw 16-bit mono PCM pieces at `sample_rate`, yielded as they are made."""
    return gateway.text_to_speech_stream(actor, text, language, voice, sample_rate)


async def speech_to_text_realtime(actor: ActorRef, language: str, prompt: str = "",
                                  keyterms: Sequence[str] = ()) -> Any:
    """A realtime transcriber (async): stream 16 kHz PCM in; speech start/end (Sarvam's VAD, unless
    SARVAM_STT_ENDPOINTING=manual), partial and final text out (providers/realtime.py)."""
    return await gateway.speech_to_text_realtime(actor, language, prompt, keyterms)


def realtime_endpointing() -> str:
    """"vad" or "manual": who ends an utterance on the realtime transcriber."""
    return gateway.realtime_endpointing()


def record_realtime_usage(actor: ActorRef, audio_ms: int) -> None:
    """Record a realtime listening session's streamed audio as speech-to-text usage."""
    gateway.record_realtime_usage(actor, audio_ms)


# Usage and cost per conversation (standalone; knxt reads its own UsageRecords and billing).
def usage_ref(ref: str) -> AbstractContextManager[None]:
    """Tag the AI calls made inside the block, e.g. with usage_ref(f"interview:{id}"): (UsageRecord.ref, the log)."""
    return gateway.usage_ref(ref)


def usage_summary(ref: str) -> dict[str, Any]:
    """Calls, tokens, characters, audio seconds and cost (INR and USD, excluding GST) of the calls tagged `ref`."""
    return gateway.usage_summary(ref)


# AI career tools (coach/modules): each use is a ToolRun and its AI calls carry the run's id.
def usage_tool(module: str, run_id: str) -> AbstractContextManager[None]:
    """Tag the AI calls made inside the block with the tool (module) and the tool run (UsageRecord, the log)."""
    return gateway.usage_tool(module, run_id)


def record_tool_run(**fields: Any) -> None:
    """Store one tool run and log it with its AI calls' cost (standalone.ai.tool_runs.record)."""
    tool_runs.record(**fields)


def tool_history(user_id: Any, module: str = "", limit: int = 50) -> dict[str, Any]:
    """The user's latest tool runs with each AI call (task, model, tokens, cost) and totals per module."""
    return tool_runs.history(user_id, module, limit)
