"""Usage logging per user action: ToolRunMixin wraps a view method listed in `actions` (HTTP method -> action name):

* every AI call made while it runs - and while a streamed response is read, and in background work started from it -
  is tagged with the module and a new run id (UsageRecord.module / tool_run: model, tokens, cost);
* when it ends (for a stream: when the stream ends), the run is stored with its status and time, and one
  "tool run" log line adds up what its AI calls cost. The run id goes back in the X-Tool-Run header.

GET reads are not runs: they make no AI calls.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Iterator
from typing import Any

from django.http import HttpRequest, HttpResponseBase

from platform_core.errors import KnxtError
from platform_core.llm import gateway as ai


def _user_id(request: Any) -> Any:
    """The person the run was for: the signed-in user, or whom a service's own sign-in acts for (request.auth.actor:
    an API key acting for a candidate, a candidate token). None when neither is known."""
    try:
        acting = getattr(getattr(request, "auth", None), "actor", None)
    except KnxtError:  # an API key call that didn't say whom it acts for (the view answers 400)
        return None
    if acting is not None:
        return acting.id
    user = getattr(request, "user", None)
    return user.pk if user is not None and getattr(user, "is_authenticated", False) else None


def _error_code(response: Any) -> str:
    data = getattr(response, "data", None)
    return str(data.get("code", "")) if isinstance(data, dict) else ""


class ToolRunMixin:
    """Put before the view class: class CreateView(ToolRunMixin, ActorView). Set `usage_module` (the usage tag,
    e.g. "ai_coach.roadmap") and `actions` (HTTP method -> action name)."""

    usage_module: str
    actions: dict[str, str] = {}

    def dispatch(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponseBase:
        action = self.actions.get((request.method or "").lower())
        if not action:
            return super().dispatch(request, *args, **kwargs)  # type: ignore[misc]
        run_id, started = str(uuid.uuid4()), time.monotonic()
        with ai.usage_tool(self.usage_module, run_id):
            response: HttpResponseBase = super().dispatch(request, *args, **kwargs)  # type: ignore[misc]
        response["X-Tool-Run"] = run_id
        fields = {"run_id": run_id, "module": self.usage_module, "action": action}
        if getattr(response, "streaming", False) and response.status_code < 400:
            response.streaming_content = self._tagged(  # type: ignore[attr-defined]
                response.streaming_content, fields, started, request)  # type: ignore[attr-defined]
            return response
        ai.record_tool_run(**fields, user_id=_user_id(request), http_status=response.status_code,
                           error_code=_error_code(response), latency_ms=int((time.monotonic() - started) * 1000))
        return response

    def _tagged(self, content: Iterator[bytes], fields: dict[str, Any], started: float,
                request: HttpRequest) -> Iterator[bytes]:
        """The stream, read with the run's tag on; the run is stored when it ends (or fails, or the client leaves)."""
        status, code = 200, ""
        try:
            with ai.usage_tool(fields["module"], fields["run_id"]):
                yield from content
        except Exception as exc:
            status, code = 500, type(exc).__name__
            raise
        finally:
            ai.record_tool_run(**fields, user_id=_user_id(request), http_status=status, error_code=code,
                               latency_ms=int((time.monotonic() - started) * 1000), streamed=True)
