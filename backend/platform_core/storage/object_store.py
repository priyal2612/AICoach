"""Object storage for resumes, recordings and reports (as knxt.core.storage: GCS in production).

With settings.OBJECT_STORE_BUCKET set, objects live in that GCS bucket (credentials from Application Default
Credentials: `gcloud auth application-default login`, or GOOGLE_APPLICATION_CREDENTIALS). Without it they live in a
folder (settings.OBJECT_STORE_DIR), as in tests. Keys are `<kind>/<owner>/<name>`; `kind` must be one of KINDS so a
module can't write anywhere. Never serve objects directly: hand out signed, expiring URLs (storage/signed_access.py)
after the owning module has checked access.
"""

from __future__ import annotations

import contextlib
import uuid
from functools import cache
from pathlib import Path
from typing import Any

from django.conf import settings

from platform_core.errors import NotFound, ValidationFailed

KINDS = ("resume", "recording", "report", "proctoring")


def _check(key: str) -> str:
    kind = key.split("/", 1)[0]
    if kind not in KINDS or ".." in key or key.startswith("/"):
        raise ValidationFailed(f"bad storage key {key!r}")
    return key


def _path(key: str) -> Path:
    return Path(settings.OBJECT_STORE_DIR) / _check(key)


def _bucket_name() -> str:
    return getattr(settings, "OBJECT_STORE_BUCKET", "") or ""


@cache
def _bucket(name: str) -> Any:
    from google.cloud import storage  # only needed in GCS mode

    # The project only matters for listing buckets; object reads and writes go by bucket name.
    project = getattr(settings, "GCS_PROJECT", "") or None
    try:
        client = storage.Client(project=project)
    except OSError:  # no project in the environment
        client = storage.Client(project="knxt-object-store")
    return client.bucket(name)


def _blob(key: str) -> Any:
    prefix = (getattr(settings, "OBJECT_STORE_PREFIX", "") or "").strip("/")
    name = f"{prefix}/{_check(key)}" if prefix else _check(key)
    return _bucket(_bucket_name()).blob(name)


def write_bytes(key: str, data: bytes) -> str:
    if _bucket_name():
        _blob(key).upload_from_string(data)
        return key
    path = _path(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return key


def append_bytes(key: str, data: bytes) -> str:
    """Add to the end of an object (a recording uploaded in pieces). GCS: the piece is composed onto the object."""
    if _bucket_name():
        blob = _blob(key)
        if not blob.exists():
            blob.upload_from_string(data)
            return key
        piece = blob.bucket.blob(f"{blob.name}.part-{uuid.uuid4().hex}")
        piece.upload_from_string(data)
        try:
            blob.compose([blob, piece])
        finally:
            piece.delete()
        return key
    path = _path(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("ab") as f:
        f.write(data)
    return key


def read_bytes(key: str) -> bytes:
    if _bucket_name():
        from google.api_core.exceptions import NotFound as GcsNotFound

        try:
            return bytes(_blob(key).download_as_bytes())
        except GcsNotFound:
            raise NotFound("The file is gone (it may have passed its retention period).") from None
    path = _path(key)
    if not path.exists():
        raise NotFound("The file is gone (it may have passed its retention period).")
    return path.read_bytes()


def delete(key: str) -> None:
    if _bucket_name():
        from google.api_core.exceptions import NotFound as GcsNotFound

        with contextlib.suppress(GcsNotFound):
            _blob(key).delete()
        return
    _path(key).unlink(missing_ok=True)


def exists(key: str) -> bool:
    if _bucket_name():
        return bool(_blob(key).exists())
    return _path(key).exists()
