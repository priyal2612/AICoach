"""Signed, expiring links to stored objects. The owning module checks who may see the object, records the access
(security/audit.py), then hands out a link; the link alone grants nothing after it expires."""

from __future__ import annotations

from django.core import signing
from django.http import HttpRequest, HttpResponse
from django.urls import path

from platform_core.errors import NotFound
from platform_core.storage import object_store

SALT = "platform_core.storage"
CONTENT_TYPES = {".wav": "audio/wav", ".webm": "video/webm", ".mp4": "video/mp4", ".json": "application/json",
                 ".pdf": "application/pdf", ".txt": "text/plain; charset=utf-8"}


def signed_url(key: str, max_age_s: int = 300) -> str:
    token = signing.dumps({"k": key, "t": max_age_s}, salt=SALT)
    return f"/api/v1/files/{token}"


def serve(request: HttpRequest, token: str) -> HttpResponse:
    try:
        claim = signing.loads(token, salt=SALT, max_age=3600)
        data = signing.loads(token, salt=SALT, max_age=claim["t"])
    except signing.BadSignature:
        raise NotFound("This link has expired.") from None
    key = data["k"]
    suffix = "." + key.rsplit(".", 1)[-1] if "." in key else ""
    kind = CONTENT_TYPES.get(suffix, "application/octet-stream")
    return HttpResponse(object_store.read_bytes(key), content_type=kind)


urlpatterns = [path("<str:token>", serve)]
