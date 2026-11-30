"""Which provider the gateway talks to (as knxt.ai.providers).

`KNXT_AI_PROVIDER` picks it (`fake` or `litellm`). The fake is the class named by `KNXT_AI_FAKE_PROVIDER` (the
coach's offline provider), so this package never imports the app it serves. Speech is chosen separately by
`KNXT_SPEECH_PROVIDER` (`sarvam` whenever SARVAM_API_KEY is set, else the fake's speech).
Tests install their own with set_provider() / set_speech().
"""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.utils.module_loading import import_string

from standalone.ai.providers.base import Provider, SpeechProvider

__all__ = ["Provider", "SpeechProvider", "get_provider", "get_speech", "provider_name", "set_provider", "set_speech"]

_override: Provider | None = None
_speech_override: SpeechProvider | None = None
_shared: dict[str, Any] = {}  # one per process: the LiteLLM SDK, the fake, Sarvam's HTTP session


def set_provider(provider: Provider | None) -> Provider | None:
    """Install a provider (tests). Returns the previous override."""
    global _override
    previous, _override = _override, provider
    return previous


def set_speech(provider: SpeechProvider | None) -> SpeechProvider | None:
    global _speech_override
    previous, _speech_override = _speech_override, provider
    return previous


def provider_name() -> str:
    return str(getattr(settings, "KNXT_AI_PROVIDER", "") or "fake")


def _fake() -> Any:
    path = settings.KNXT_AI_FAKE_PROVIDER
    if path not in _shared:
        _shared[path] = import_string(path)()
    return _shared[path]


def get_provider() -> Provider:
    if _override is not None:
        return _override
    name = provider_name()
    if name == "fake":
        return _fake()  # type: ignore[no-any-return]
    if name == "litellm":
        if "litellm" not in _shared:
            from standalone.ai.providers.litellm import LiteLLMProvider

            _shared["litellm"] = LiteLLMProvider()
        return _shared["litellm"]  # type: ignore[no-any-return]
    raise ImproperlyConfigured(f"KNXT_AI_PROVIDER must be 'fake' or 'litellm', not {name!r}")


def get_speech() -> SpeechProvider:
    if _speech_override is not None:
        return _speech_override
    name = str(getattr(settings, "KNXT_SPEECH_PROVIDER", "") or "fake")
    if name == "fake":
        return _fake().speech  # type: ignore[no-any-return]
    if name != "sarvam":
        raise ImproperlyConfigured(f"KNXT_SPEECH_PROVIDER must be 'fake' or 'sarvam', not {name!r}")
    if "sarvam" not in _shared:
        from standalone.ai.providers.sarvam import SarvamSpeech

        _shared["sarvam"] = SarvamSpeech()
    return _shared["sarvam"]  # type: ignore[no-any-return]
