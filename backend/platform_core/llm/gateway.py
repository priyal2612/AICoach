"""knxt.ai.public: every model call goes through here (LiteLLM behind the gateway; prompts registered per task).

generate(actor, task, input, output_model) runs a task registered with register_prompt() and returns a schema-valid
output_model. Errors: AIError and its subclasses (ai_refused 422, ai_output_invalid 502, ai_unavailable 503); budget
errors are EntitlementExceeded (402). Call outside transaction.atomic().

speech_to_text_native and text_to_speech_stream (the live interview) are not in knxt.ai.public yet: inside knxt they
fall back to speech_to_text (English) and one whole text_to_speech WAV, until a CCR adds them.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import AbstractContextManager, nullcontext
from typing import TYPE_CHECKING, Any

from platform_core import on_knxt

if TYPE_CHECKING or not on_knxt():
    from standalone.ai.errors import AIError, AIOutputInvalid, AIRefused, AIUnavailable
    from standalone.ai.providers.base import ProviderError  # a provider connection failed mid-stream (realtime)
    from standalone.ai.public import (
        generate,
        realtime_endpointing,
        record_realtime_usage,
        record_tool_run,
        register_prompt,
        speech_to_text,
        speech_to_text_native,
        speech_to_text_realtime,
        stream_chat,
        text_to_speech,
        text_to_speech_stream,
        tool_history,
        usage_ref,
        usage_summary,
        usage_tool,
    )
else:
    from knxt.ai.errors import AIError, AIOutputInvalid, AIRefused, AIUnavailable
    from knxt.ai.public import generate, register_prompt, speech_to_text, stream_chat, text_to_speech
    from knxt.contracts.actor import ActorRef
    from knxt.contracts.voice import Transcript

    WAV_HEADER = 44

    class ProviderError(Exception):
        pass

    def usage_ref(ref: str) -> AbstractContextManager[None]:
        return nullcontext()  # knxt's UsageRecord has no ref yet

    def usage_summary(ref: str) -> dict[str, Any]:
        return {}

    def usage_tool(module: str, run_id: str) -> AbstractContextManager[None]:
        return nullcontext()  # knxt's UsageRecord has no module or tool run yet

    def record_tool_run(**fields: Any) -> None:
        return None  # knxt keeps its own usage records and request logs

    def tool_history(user_id: Any, module: str = "", limit: int = 50) -> dict[str, Any]:
        return {"runs": [], "by_module": {}}

    async def speech_to_text_realtime(actor: ActorRef, language: str, prompt: str = "",
                                      keyterms: Any = ()) -> Any:
        raise AIUnavailable()  # not in knxt.ai yet: the page uploads each spoken stretch instead

    def realtime_endpointing() -> str:
        return "manual"

    def record_realtime_usage(actor: ActorRef, audio_ms: int) -> None:
        return None

    def speech_to_text_native(actor: ActorRef, audio: bytes, language: str) -> Transcript:
        return speech_to_text(actor, audio, language)

    def text_to_speech_stream(actor: ActorRef, text: str, language: str, voice: str | None = None,
                              sample_rate: int = 16000) -> Iterator[bytes]:
        wav = text_to_speech(actor, text, language, voice, sample_rate)
        if len(wav) > WAV_HEADER:
            yield wav[WAV_HEADER:]

__all__ = [
    "AIError",
    "AIOutputInvalid",
    "AIRefused",
    "AIUnavailable",
    "ProviderError",
    "generate",
    "realtime_endpointing",
    "record_realtime_usage",
    "record_tool_run",
    "register_prompt",
    "speech_to_text",
    "speech_to_text_native",
    "speech_to_text_realtime",
    "stream_chat",
    "text_to_speech",
    "text_to_speech_stream",
    "tool_history",
    "usage_ref",
    "usage_summary",
    "usage_tool",
]
