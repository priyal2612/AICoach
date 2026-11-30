"""One log line per API request (method, path, status, time, user id), and the request's AI calls tagged with the
object it is about (`interview:<id>`, `session:<id>` ...) so their usage and cost can be added up later."""

from __future__ import annotations

import logging
import re
import time
import uuid
from collections.abc import Callable
from contextlib import nullcontext
from typing import Any

from django.http import HttpRequest, HttpResponseBase

from platform_core.observability.tracing import TRACE_ID
from standalone.ai.gateway import usage_ref

log = logging.getLogger("standalone.requests")
OBJECT = re.compile(r"/api/v1/(?:coach|interview)/(?P<kind>[a-z-]+)/(?P<id>[0-9a-f]{8}-[0-9a-f-]{27})")
KINDS = {"sessions": "interview", "conversations": "conversation", "roadmaps": "roadmap",
         "resume-reviews": "resume_review", "resumes": "resume"}


def ref_for(path: str) -> str:
    found = OBJECT.search(path)
    if not found:
        return ""
    return f"{KINDS.get(found['kind'], found['kind'])}:{found['id']}"


class RequestLogMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponseBase]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponseBase:
        started, ref = time.monotonic(), ref_for(request.path)
        TRACE_ID.set(request.headers.get("X-Trace-Id", "")[:32] or uuid.uuid4().hex[:16])
        with usage_ref(ref) if ref else nullcontext():
            response = self.get_response(request)
        user: Any = getattr(request, "user", None)  # set by DRF once the view authenticated the request
        log.info("request", extra={
            "method": request.method, "path": request.path, "status": response.status_code,
            "ms": int((time.monotonic() - started) * 1000), "streamed": bool(getattr(response, "streaming", False)),
            "user_id": str(user.pk) if getattr(user, "is_authenticated", False) and user.pk else "", "ref": ref,
            "trace_id": TRACE_ID.get()})
        response["X-Trace-Id"] = TRACE_ID.get()
        return response
