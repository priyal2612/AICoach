"""LiteLLM provider (the Python SDK): a compact copy of knxt.ai.providers.litellm - chat and streamed chat only.

Keys come from the environment (OPENAI_API_KEY, GEMINI_API_KEY, ANTHROPIC_API_KEY), which LiteLLM reads itself.
The gateway retries, so LiteLLM's own retries are off. Provider error messages can echo the input: only the error
class and status are kept.
"""

from __future__ import annotations

from collections.abc import Iterator
from decimal import Decimal
from typing import Any

from standalone.ai.providers.base import ChatRequest, ChatResult, ProviderError, StreamPiece, Usage

CHAT_TIMEOUT_SECONDS = 120
STREAM_TIMEOUT_SECONDS = 30
_RETRYABLE_STATUS = {408, 409, 429, 500, 502, 503, 504}
_RETRYABLE_NAMES = {"Timeout", "APITimeoutError", "APIConnectionError", "RateLimitError", "ServiceUnavailableError",
                    "InternalServerError", "ServiceUnavailable", "TooManyRequests", "DeadlineExceeded",
                    "ResourceExhausted", "Aborted"}


def is_retryable(exc: BaseException) -> bool:
    """Rate limits, timeouts, connection drops and 5xx answers are worth another try; the rest are not."""
    if isinstance(exc, (TimeoutError, ConnectionError)):
        return True
    names = {cls.__name__ for cls in type(exc).__mro__}
    if names & {"BadRequestError", "AuthenticationError", "PermissionDeniedError", "NotFoundError"}:
        return False
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    return bool(names & _RETRYABLE_NAMES) or status in _RETRYABLE_STATUS


def provider_error(exc: BaseException) -> ProviderError:
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    return ProviderError(f"{type(exc).__name__} (status {status})", retryable=is_retryable(exc))


def _as_dict(response: Any) -> dict[str, Any]:
    return response.model_dump() if hasattr(response, "model_dump") else dict(response)


def _filtered(exc: BaseException) -> bool:
    return "ContentPolicyViolationError" in {cls.__name__ for cls in type(exc).__mro__}


class LiteLLMProvider:
    name = "litellm"

    def __init__(self, client: Any = None) -> None:
        self._client = client

    @property
    def client(self) -> Any:
        if self._client is None:
            import litellm

            self._client = litellm
        return self._client

    @staticmethod
    def _body(request: ChatRequest) -> dict[str, Any]:
        body: dict[str, Any] = {"model": request.model, "messages": request.messages}
        if request.json_schema:  # structured output; a streamed conversation turn is plain text
            body["response_format"] = {"type": "json_schema", "json_schema": {
                "name": request.schema_name, "schema": request.json_schema, "strict": True}}
        if request.effort == "none" and request.model.startswith("gemini/") and "lite" in request.model:
            pass  # Flash-Lite doesn't think by default and rejects a thinking budget of 0 (HTTP 400)
        elif request.effort == "none" and request.model.startswith("gemini/"):
            # LiteLLM's reasoning_effort="none" doesn't stop Gemini 3.x thinking (~400-600 hidden tokens, 3x slower);
            # Gemini's own thinkingConfig does. Measured on gemini-3.8-flash: 7.2 s -> 2.3 s for a question.
            body["extra_body"] = {"generationConfig": {"thinkingConfig": {"thinkingBudget": 0}}}
        elif request.effort:
            body["reasoning_effort"] = request.effort
        if request.max_output_tokens:
            body["max_completion_tokens"] = request.max_output_tokens
        return body

    @staticmethod
    def _cost(response: Any) -> Decimal | None:
        cost = (getattr(response, "_hidden_params", None) or {}).get("response_cost")
        return None if cost is None else Decimal(str(cost))

    def complete(self, request: ChatRequest) -> ChatResult:
        kwargs = {**self._body(request), "timeout": CHAT_TIMEOUT_SECONDS, "num_retries": 0,
                  "drop_params": True}  # a parameter a route's model lacks (e.g. effort) is dropped, not an error
        try:
            response = self.client.completion(**kwargs)
        except Exception as exc:
            if _filtered(exc):
                return ChatResult(content=None, finish_reason="content_filter")
            raise provider_error(exc) from None
        data = _as_dict(response)
        choice = data["choices"][0]
        message, usage = choice.get("message") or {}, data.get("usage") or {}
        return ChatResult(content=message.get("content"), finish_reason=choice.get("finish_reason") or "",
                          refusal=message.get("refusal"),
                          usage=Usage(input_tokens=usage.get("prompt_tokens") or 0,
                                      output_tokens=usage.get("completion_tokens") or 0,
                                      cost_usd=self._cost(response)))

    def stream(self, request: ChatRequest) -> Iterator[StreamPiece]:
        kwargs = {**self._body(request), "stream": True, "stream_options": {"include_usage": True},
                  "timeout": STREAM_TIMEOUT_SECONDS, "num_retries": 0, "drop_params": True}
        try:
            response = self.client.completion(**kwargs)
        except Exception as exc:
            if _filtered(exc):
                return iter([StreamPiece(finish_reason="content_filter")])
            raise provider_error(exc) from None
        return self._pieces(response)

    @staticmethod
    def _pieces(response: Any) -> Iterator[StreamPiece]:
        try:
            for chunk in response:
                data = _as_dict(chunk)
                choice = (data.get("choices") or [{}])[0]
                usage = data.get("usage")  # the last chunk, with stream_options.include_usage
                yield StreamPiece(text=(choice.get("delta") or {}).get("content") or "",
                                  finish_reason=choice.get("finish_reason"),
                                  usage=Usage(input_tokens=usage.get("prompt_tokens") or 0,
                                              output_tokens=usage.get("completion_tokens") or 0) if usage else None)
        except Exception as exc:
            raise provider_error(exc) from None
