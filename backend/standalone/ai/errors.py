"""Typed errors of the AI gateway (copy of knxt.ai.errors). Each is a KnxtError, so the API renders problem+json with
a stable `code`. Callers catch `AIError` (or let the API render it); they never parse `detail`."""

from __future__ import annotations

from standalone.core.errors import EntitlementExceeded, KnxtError


class AIError(KnxtError):
    """The model call did not produce a usable answer."""

    status, code, title = 502, "ai_error", "The AI service could not complete this request"


class AIUnavailable(AIError):
    """The provider failed (after retries) or no provider is reachable."""

    status, code, title = 503, "ai_unavailable", "The AI service is unavailable right now. Try again shortly"


class AIOutputInvalid(AIError):
    """The answer was cut off, empty, not JSON or not valid against the output model. `reason` says which."""

    status, code, title = 502, "ai_output_invalid", "The AI service returned an answer we could not use"


class UnknownTask(AIError):
    """No prompt is registered for the task (or the requested version): a programming error, so 500."""

    status, code, title = 500, "ai_task_unknown", "This AI task is not available"


class AIRefused(AIError):
    """The model declined (refusal or content filter), on the task's route and on its fallback, if any."""

    status, code, title = 422, "ai_refused", "The AI service declined this request"


class AIBudgetExceeded(EntitlementExceeded):
    """Daily AI budget used up: 402 entitlement_exceeded. (knxt enforces budgets; the standalone gateway does not.)"""

    title = "Your daily allowance for AI features is used up"
