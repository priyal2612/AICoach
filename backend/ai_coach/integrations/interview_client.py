"""The Coach's adapter to AI Interview. The Coach never imports Interview internals or reads its tables:

* InProcessInterviewClient - same deployment: calls ai_interview.public directly (the default).
* HttpInterviewClient - separate deployment: the same calls over Interview's authenticated HTTP API, forwarding the
  candidate's credentials (standalone: the dev header; knxt: the user's access token).

Both pass only a validated configuration and stable ids - never the Coach conversation. settings.
AI_COACH_INTERVIEW_CLIENT picks one.
"""

from __future__ import annotations

from typing import Any, Protocol
from uuid import UUID

import requests
from django.conf import settings

from ai_interview import public as interview
from platform_core.errors import KnxtError
from platform_core.security.actor import ActorRef

InterviewConfig = interview.InterviewConfig
InterviewPreview = interview.InterviewPreview
SessionView = interview.SessionView
ReportSummary = interview.ReportSummary


class InterviewClient(Protocol):
    def preview(self, actor: ActorRef, config: InterviewConfig) -> InterviewPreview: ...

    def create(self, actor: ActorRef, config: InterviewConfig, *, consents: list[str], idempotency_key: str,
               source_ref: str) -> SessionView: ...

    def report_summary(self, actor: ActorRef, session_id: UUID) -> ReportSummary | None: ...

    def url(self, session_id: UUID) -> str: ...


class InProcessInterviewClient:
    def preview(self, actor: ActorRef, config: InterviewConfig) -> InterviewPreview:
        return interview.preview_interview(actor, config)

    def create(self, actor: ActorRef, config: InterviewConfig, *, consents: list[str], idempotency_key: str,
               source_ref: str) -> SessionView:
        return interview.create_interview(actor, interview.CreateInterview(
            config=config, consents=consents, idempotency_key=idempotency_key, source="coach",  # type: ignore[arg-type]
            source_ref=source_ref))

    def report_summary(self, actor: ActorRef, session_id: UUID) -> ReportSummary | None:
        return interview.get_report_summary(actor, session_id)

    def url(self, session_id: UUID) -> str:
        return interview.interview_url(session_id)


class InterviewUnavailable(KnxtError):
    status, code, title = 503, "interview_unavailable", "AI Interview is not reachable right now"


class HttpInterviewClient:
    """For a separate Interview deployment. Same contracts, over HTTP with timeouts; errors map to KnxtError."""

    def __init__(self, base_url: str | None = None, timeout_s: float = 10) -> None:
        self.base = (base_url or settings.AI_COACH_INTERVIEW_URL).rstrip("/")
        self.timeout = timeout_s

    def _headers(self, actor: ActorRef, key: str = "") -> dict[str, str]:
        headers = {"X-User-Id": str(actor.id)}  # knxt: "Authorization: Bearer <the user's access token>"
        if key:
            headers["Idempotency-Key"] = key
        return headers

    def _call(self, method: str, path: str, actor: ActorRef, key: str = "", body: Any = None) -> Any:
        try:
            r = requests.request(method, f"{self.base}/{path}", json=body, headers=self._headers(actor, key),
                                 timeout=self.timeout)
        except requests.RequestException as e:
            raise InterviewUnavailable(str(e)[:200]) from None
        if r.status_code >= 400:
            data = r.json() if r.headers.get("content-type", "").startswith("application") else {}
            err = KnxtError(data.get("detail", r.reason))
            err.status, err.code = r.status_code, data.get("code", "interview_error")  # type: ignore[misc]
            raise err
        return r.json() if r.content else None

    def preview(self, actor: ActorRef, config: InterviewConfig) -> InterviewPreview:
        return InterviewPreview.model_validate(self._call("POST", "sessions/preview", actor,
                                                          body=config.model_dump(mode="json")))

    def create(self, actor: ActorRef, config: InterviewConfig, *, consents: list[str], idempotency_key: str,
               source_ref: str) -> SessionView:
        body = {"config": config.model_dump(mode="json"), "consents": consents, "source": "coach",
                "source_ref": source_ref}
        return SessionView.model_validate(self._call("POST", "sessions", actor, idempotency_key, body))

    def report_summary(self, actor: ActorRef, session_id: UUID) -> ReportSummary | None:
        data = self._call("GET", f"sessions/{session_id}/summary", actor)
        return ReportSummary.model_validate(data) if data else None

    def url(self, session_id: UUID) -> str:
        return interview.interview_url(session_id)


def client() -> InterviewClient:
    if settings.AI_COACH_INTERVIEW_CLIENT == "http":
        return HttpInterviewClient()
    return InProcessInterviewClient()
