"""The Coach's adapter to the AI Interview service (the separate AiInterview project). The Coach never runs an
interview itself: it asks the service for one over HTTP and sends the candidate to the join link it returns.

    POST {AI_COACH_INTERVIEW_URL}/v1/interviews   Authorization: Bearer {AI_COACH_INTERVIEW_API_KEY}
      -> {interview_id, join_url, status, expires_at, status_url, report_url}

When the interview is finished the service POSTs `interview.completed` to the Coach's webhook
(/api/v1/coach/interview-webhook), signed with AI_COACH_INTERVIEW_WEBHOOK_SECRET; verify_webhook() checks it.

Only a validated request goes out: the role and options the candidate confirmed, their first name and the Coach's own
ids in `metadata` - never the conversation.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from typing import Any, Literal

import requests
from django.conf import settings
from pydantic import BaseModel, ConfigDict, Field

from platform_core.errors import KnxtError

Level = Literal["fresher", "junior", "mid-level", "senior"]


class InterviewRequest(BaseModel):
    """The part of the service's POST /v1/interviews body the Coach sets (AiInterview/ai_interview/models.py)."""

    model_config = ConfigDict(extra="forbid")

    role: str = Field(min_length=1, max_length=120)
    level: Level = "mid-level"
    company: str = Field(default="", max_length=120)
    mock: bool = True  # the Coach only sets up practice interviews
    questions: int = Field(default=4, ge=1, le=10)
    focus: str = Field(default="", max_length=300)
    language: Literal["en-IN", "hi-IN", "auto"] = "en-IN"
    max_minutes: int = Field(default=30, ge=3, le=90)


class Launch(BaseModel):
    """What POST /v1/interviews returns."""

    model_config = ConfigDict(extra="ignore")

    interview_id: str
    join_url: str
    status: str
    expires_at: str = ""


class InterviewUnavailable(KnxtError):
    status, code, title = 503, "interview_unavailable", "AI Interview is not reachable right now"


class InterviewError(KnxtError):
    status, code, title = 502, "interview_error", "AI Interview refused the request"


class InterviewClient:
    def __init__(self, base_url: str | None = None, api_key: str | None = None, timeout_s: float = 15) -> None:
        self.base = (base_url or settings.AI_COACH_INTERVIEW_URL).rstrip("/")
        self.api_key = api_key if api_key is not None else settings.AI_COACH_INTERVIEW_API_KEY
        self.timeout = timeout_s

    def _call(self, method: str, path: str, body: Any = None) -> Any:
        if not self.api_key:
            raise InterviewUnavailable("AI_COACH_INTERVIEW_API_KEY is not set")
        try:
            r = requests.request(method, f"{self.base}{path}", json=body, timeout=self.timeout,
                                 headers={"Authorization": f"Bearer {self.api_key}"})
        except requests.RequestException as e:
            raise InterviewUnavailable(str(e)[:200]) from None
        if r.status_code >= 400:
            try:
                err = r.json()["error"]
            except (ValueError, KeyError, TypeError):
                err = {"code": "http_error", "message": r.reason}
            raise InterviewError(f"{err.get('code', '')}: {err.get('message', '')}"[:200])
        return r.json() if r.content else None

    def start(self, request: InterviewRequest, *, candidate: dict[str, str], resume_text: str = "",
              metadata: dict[str, str] | None = None) -> Launch:
        body: dict[str, Any] = {**request.model_dump(mode="json"), "candidate": candidate,
                                "candidate_sees_report": True, "metadata": metadata or {}}
        if resume_text:
            body["resume_text"] = resume_text[:60000]
        if settings.AI_COACH_PUBLIC_URL:
            body["webhook_url"] = f"{settings.AI_COACH_PUBLIC_URL.rstrip('/')}/api/v1/coach/interview-webhook"
        return Launch.model_validate(self._call("POST", "/v1/interviews", body))

    def report(self, interview_id: str) -> dict[str, Any]:
        return self._call("GET", f"/v1/interviews/{interview_id}/report")  # type: ignore[no-any-return]


def client() -> InterviewClient:
    return InterviewClient()


def webhook_secret() -> str:
    return settings.AI_COACH_INTERVIEW_WEBHOOK_SECRET or settings.AI_COACH_INTERVIEW_API_KEY


def verify_webhook(body: bytes, signature: str, secret: str, tolerance_s: int = 300) -> dict[str, Any]:
    """The event, after checking X-AI-Interview-Signature (t=<unix>,v1=HMAC-SHA256(secret, "<t>." + body)).
    Raises ValueError when it doesn't match or is older than `tolerance_s`. Same rule as the service's client.py."""
    parts = dict(p.split("=", 1) for p in signature.split(",") if "=" in p)
    try:
        ts = int(parts["t"])
    except (KeyError, ValueError):
        raise ValueError("bad signature header") from None
    good = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    if not secret or not hmac.compare_digest(good, parts.get("v1", "")):
        raise ValueError("signature mismatch")
    if abs(time.time() - ts) > tolerance_s:
        raise ValueError("signature too old")
    return json.loads(body)  # type: ignore[no-any-return]
