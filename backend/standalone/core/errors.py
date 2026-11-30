"""Domain errors and the problem+json (RFC 9457) renderer. Every API error carries a stable `code`."""

from __future__ import annotations

import logging
from typing import Any

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.http import Http404
from rest_framework import exceptions as drf
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

log = logging.getLogger(__name__)

PROBLEM_CONTENT_TYPE = "application/problem+json"
PROBLEM_TYPE_BASE = "https://docs.konnectnxt.com/errors/"


class KnxtError(Exception):
    """Base for errors that services raise and the API renders. Subclasses fix status and code."""

    status = 400
    code = "bad_request"
    title = "Bad request"

    def __init__(self, detail: str | None = None, **extra: Any) -> None:
        super().__init__(detail or self.title)
        self.detail = detail or self.title
        self.extra = extra


class NotFound(KnxtError):
    status, code, title = 404, "not_found", "Not found"


class PermissionDenied(KnxtError):
    status, code, title = 403, "permission_denied", "You do not have permission to do this"


class Conflict(KnxtError):
    status, code, title = 409, "conflict", "Conflict"


class ValidationFailed(KnxtError):
    status, code, title = 400, "validation_failed", "Validation failed"

    def __init__(self, detail: str | None = None, errors: dict | None = None, **extra: Any) -> None:
        super().__init__(detail, **extra)
        if errors is not None:
            self.extra["errors"] = errors


class EntitlementExceeded(KnxtError):
    status, code, title = 402, "entitlement_exceeded", "Your plan's allowance for this action is used up"


class IdempotencyKeyRequired(KnxtError):
    status, code, title = 400, "idempotency_key_required", "This request needs an Idempotency-Key header"


class IdempotencyKeyReused(KnxtError):
    status, code, title = 422, "idempotency_key_reused", "This Idempotency-Key was used with a different request"


class IdempotencyInProgress(KnxtError):
    status, code, title = 409, "idempotency_in_progress", "A request with this Idempotency-Key is still running"


class LimitReached(KnxtError):
    """A per-person cap on an action that reaches outside KonnectNXT (e.g. emails to third parties)."""

    status, code, title = 429, "limit_reached", "You have reached today's limit for this"


class ReauthenticationRequired(KnxtError):
    """The action needs a fresh sign-in (passwordless accounts sign in again with an emailed code)."""

    status, code, title = 401, "reauthentication_required", "Please sign in again to continue"


class FeatureUnavailable(KnxtError):
    """The feature is switched off (feature flag) for this user or environment."""

    status, code, title = 404, "feature_unavailable", "This feature isn't available yet"


class LinkExpired(KnxtError):
    status, code, title = 410, "link_expired", "This link has expired"


class CodeExpired(KnxtError):
    status, code, title = 410, "code_expired", "This code has expired. Ask for a new one"


class TooManyAttempts(KnxtError):
    status, code, title = 429, "too_many_attempts", "Too many wrong codes. Ask for a new one"


class ContractNotReady(KnxtError):
    """A frozen public.py stub whose real implementation has not landed yet."""

    status, code, title = 501, "contract_not_ready", "This capability is not available yet"


class TenantScopeError(RuntimeError):
    """Programming error: a tenant model was queried without an org filter."""


# DRF exception class -> stable code
_DRF_CODES: dict[type[drf.APIException], str] = {
    drf.ValidationError: "validation_failed",
    drf.ParseError: "malformed_request",
    drf.AuthenticationFailed: "authentication_failed",
    drf.NotAuthenticated: "not_authenticated",
    drf.PermissionDenied: "permission_denied",
    drf.NotFound: "not_found",
    drf.MethodNotAllowed: "method_not_allowed",
    drf.NotAcceptable: "not_acceptable",
    drf.UnsupportedMediaType: "unsupported_media_type",
    drf.Throttled: "throttled",
}


def problem(status: int, code: str, title: str, detail: str | None, instance: str | None, **extra: Any) -> dict:
    body: dict[str, Any] = {
        "type": PROBLEM_TYPE_BASE + code,
        "title": title,
        "status": status,
        "code": code,
        "detail": detail or title,
    }
    if instance:
        body["instance"] = instance
    body.update(extra)
    return body


def _instance(context: dict) -> str | None:
    request = context.get("request")
    return getattr(request, "path", None)


def problem_exception_handler(exc: Exception, context: dict) -> Response | None:
    instance = _instance(context)
    if isinstance(exc, KnxtError):
        body = problem(exc.status, exc.code, exc.title, exc.detail, instance, **exc.extra)
        return Response(body, status=exc.status, content_type=PROBLEM_CONTENT_TYPE)

    if isinstance(exc, Http404):
        exc = drf.NotFound()
    elif isinstance(exc, DjangoPermissionDenied):
        exc = drf.PermissionDenied()

    response = drf_exception_handler(exc, context)
    if response is None:
        return None  # unhandled -> 500 via Django; logged by Django (Cloud Error Reporting)
    assert isinstance(exc, drf.APIException)
    code = next((c for cls, c in _DRF_CODES.items() if isinstance(exc, cls)), "error")
    extra: dict[str, Any] = {}
    if isinstance(exc, drf.ValidationError):
        detail = "One or more fields are invalid."
        extra["errors"] = exc.detail if isinstance(exc.detail, dict) else {"non_field_errors": exc.detail}
    else:
        detail = str(exc.detail)
    wait = getattr(exc, "wait", None)
    if isinstance(exc, drf.Throttled) and wait is not None:
        extra["retry_after"] = int(wait)
    title = str(getattr(exc, "default_detail", "Error"))
    response.data = problem(response.status_code, code, title, detail, instance, **extra)
    response.content_type = PROBLEM_CONTENT_TYPE
    return response

