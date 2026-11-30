"""knxt.ai.public: every model call goes through here (LiteLLM behind the gateway; prompts registered per task).

generate(actor, task, input, output_model) runs a task registered with register_prompt() and returns a schema-valid
output_model. Errors: AIError and its subclasses (ai_refused 422, ai_output_invalid 502, ai_unavailable 503); budget
errors are EntitlementExceeded (402). Call outside transaction.atomic().
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from coach.platform import on_knxt

if TYPE_CHECKING or not on_knxt():
    from standalone.ai.errors import AIError, AIOutputInvalid, AIRefused, AIUnavailable
    from standalone.ai.public import generate, register_prompt, speech_to_text, stream_chat, text_to_speech
else:
    from knxt.ai.errors import AIError, AIOutputInvalid, AIRefused, AIUnavailable
    from knxt.ai.public import generate, register_prompt, speech_to_text, stream_chat, text_to_speech

__all__ = ["AIError", "AIOutputInvalid", "AIRefused", "AIUnavailable", "generate", "register_prompt",
           "speech_to_text", "stream_chat", "text_to_speech"]
