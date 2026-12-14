"""Object storage for resumes, recordings, transcripts, reports and proctoring reports: always a GCS bucket.

Files live in settings.OBJECT_STORE_BUCKET (credentials from Application Default Credentials:
`gcloud auth application-default login`, or GOOGLE_APPLICATION_CREDENTIALS). Nothing is ever saved on local disk:
without a bucket, saving fails with StorageNotConfigured. Only the test settings may point OBJECT_STORE_TEST_DIR at a
folder (tests have no network). Keys are `<kind>/<owner>/<name>` (names: storage/naming.py); `kind` must be one of
KINDS so a module can't write anywhere. Never serve objects directly: hand out signed, expiring URLs
(storage/signed_access.py) after the owning module has checked access.
"""

from __future__ import annotations

import contextlib
import shutil
import uuid
from functools import cache
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from platform_core.errors import NotFound, ValidationFailed

KINDS = ("resume", "recording", "transcript", "report", "proctoring")


class StorageNotConfigured(ImproperlyConfigured):
    pass


def _check(key: str) -> str:
    kind = key.split("/", 1)[0]
    if kind not in KINDS or ".." in key or key.startswith("/"):
        raise ValidationFailed(f"bad storage key {key!r}")
    return key


def _bucket_name() -> str:
    return getattr(settings, "OBJECT_STORE_BUCKET", "") or ""


def _test_dir() -> Path | None:
    """Tests only (config/settings/test.py): a folder instead of the bucket."""
    d = getattr(settings, "OBJECT_STORE_TEST_DIR", "") or ""
    return Path(d) if d and not _bucket_name() else None


def _local(key: str) -> Path | None:
    d = _test_dir()
    if d is not None:
        return d / _check(key)
    if not _bucket_name():
        raise StorageNotConfigured(
            "File storage isn't configured: set OBJECT_STORE_BUCKET (a GCS bucket) in AICoach/.env. "
            "Files are never saved on local disk.")
    return None


@cache
def _bucket(name: str) -> Any:
    from google.cloud import storage  # type: ignore[attr-defined]  # the library ships no type information

    # The project only matters for listing buckets; object reads and writes go by bucket name.
    project = getattr(settings, "GCS_PROJECT", "") or None
    try:
        client = storage.Client(project=project)
    except OSError:  # no project in the environment
        client = storage.Client(project="knxt-object-store")
    return client.bucket(name)


def _name(key: str) -> str:
    prefix = (getattr(settings, "OBJECT_STORE_PREFIX", "") or "").strip("/")
    return f"{prefix}/{_check(key)}" if prefix else _check(key)


def _blob(key: str) -> Any:
    return _bucket(_bucket_name()).blob(_name(key))


def write_bytes(key: str, data: bytes, content_type: str | None = None) -> str:
    path = _local(key)
    if path is None:
        _blob(key).upload_from_string(data, content_type=content_type)
        return key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return key


def append_bytes(key: str, data: bytes, content_type: str | None = None) -> str:
    """Add to the end of an object (a recording uploaded in pieces). GCS: the piece is composed onto the object."""
    path = _local(key)
    if path is None:
        blob = _blob(key)
        if not blob.exists():
            blob.upload_from_string(data, content_type=content_type)
            return key
        piece = blob.bucket.blob(f"{blob.name}.part-{uuid.uuid4().hex}")
        piece.upload_from_string(data)
        try:
            blob.compose([blob, piece])
        finally:
            piece.delete()
        return key
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("ab") as f:
        f.write(data)
    return key


def read_bytes(key: str) -> bytes:
    path = _local(key)
    if path is None:
        from google.api_core.exceptions import NotFound as GcsNotFound

        try:
            return bytes(_blob(key).download_as_bytes())
        except GcsNotFound:
            raise NotFound("The file is gone (it may have passed its retention period).") from None
    if not path.exists():
        raise NotFound("The file is gone (it may have passed its retention period).")
    return path.read_bytes()


def delete(key: str) -> None:
    path = _local(key)
    if path is None:
        from google.api_core.exceptions import NotFound as GcsNotFound

        with contextlib.suppress(GcsNotFound):
            _blob(key).delete()
        return
    path.unlink(missing_ok=True)


def delete_prefix(prefix: str) -> int:
    """Delete every object under `<kind>/<owner>/` (erasure). Returns how many were deleted."""
    if prefix.count("/") < 2 or not prefix.endswith("/"):
        raise ValidationFailed(f"bad storage prefix {prefix!r}")  # never a whole kind, never the whole bucket
    path = _local(prefix)
    if path is None:
        from google.api_core.exceptions import NotFound as GcsNotFound

        n = 0
        for blob in _bucket(_bucket_name()).list_blobs(prefix=_name(prefix)):
            with contextlib.suppress(GcsNotFound):
                blob.delete()
                n += 1
        return n
    n = sum(1 for p in path.rglob("*") if p.is_file()) if path.exists() else 0
    shutil.rmtree(path, ignore_errors=True)
    return n


def exists(key: str) -> bool:
    path = _local(key)
    if path is None:
        return bool(_blob(key).exists())
    return path.exists()
