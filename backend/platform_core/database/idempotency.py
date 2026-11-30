"""Idempotent mutations (as knxt.core.idempotency): the client sends an `Idempotency-Key` header; the first request
runs and its response is stored; a retry with the same key and body gets the stored response instead of running
again. The same key with a different body is 422; a retry while the first is still running is 409.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from functools import wraps
from typing import Any

from django.db import IntegrityError, transaction
from rest_framework.request import Request
from rest_framework.response import Response

from platform_core.errors import Conflict, ValidationFailed
from platform_core.models import IdempotencyRecord
from platform_core.security.actor import actor_from_request, user_id

HEADER = "Idempotency-Key"


def _hash(body: Any) -> str:
    return hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()


def idempotent(scope: str, required: bool = False) -> Callable:
    """Decorate a DRF view method. Without the header the request just runs (unless `required`)."""

    def wrap(view: Callable[..., Response]) -> Callable[..., Response]:
        @wraps(view)
        def run(self: Any, request: Request, *args: Any, **kwargs: Any) -> Response:
            key = request.headers.get(HEADER, "").strip()[:120]
            if not key:
                if required:
                    raise ValidationFailed(f"Send an {HEADER} header with this request.")
                return view(self, request, *args, **kwargs)
            uid = user_id(actor_from_request(request))
            digest = _hash({"body": request.data, "path": request.path})
            try:
                with transaction.atomic():
                    record = IdempotencyRecord.objects.create(user_id=uid, scope=scope, key=key, request_hash=digest)
            except IntegrityError:
                existing = IdempotencyRecord.objects.get(user_id=uid, scope=scope, key=key)
                if existing.request_hash != digest:
                    raise ValidationFailed(f"This {HEADER} was used for a different request.") from None
                if existing.status_code is None:
                    raise Conflict("The first request with this key is still running.") from None
                return Response(existing.response, status=existing.status_code, headers={"Idempotent-Replay": "true"})
            try:
                response = view(self, request, *args, **kwargs)
            except Exception:
                record.delete()  # a failed attempt may be retried with the same key
                raise
            if response.status_code < 500:
                record.status_code, record.response = response.status_code, response.data
                record.save(update_fields=["status_code", "response", "updated_at"])
            else:
                record.delete()
            return response

        return run

    return wrap
