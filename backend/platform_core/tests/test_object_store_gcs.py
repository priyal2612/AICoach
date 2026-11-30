"""The object store in GCS mode (OBJECT_STORE_BUCKET set), against an in-memory bucket: no network."""

from __future__ import annotations

import pytest
from google.api_core.exceptions import NotFound as GcsNotFound

from platform_core.errors import NotFound, ValidationFailed
from platform_core.storage import object_store


class FakeBlob:
    def __init__(self, bucket: FakeBucket, name: str) -> None:
        self.bucket, self.name = bucket, name

    def upload_from_string(self, data: bytes) -> None:
        self.bucket.objects[self.name] = bytes(data)

    def download_as_bytes(self) -> bytes:
        if self.name not in self.bucket.objects:
            raise GcsNotFound("no such object")
        return self.bucket.objects[self.name]

    def exists(self) -> bool:
        return self.name in self.bucket.objects

    def delete(self) -> None:
        if self.bucket.objects.pop(self.name, None) is None:
            raise GcsNotFound("no such object")

    def compose(self, sources: list[FakeBlob]) -> None:
        self.bucket.objects[self.name] = b"".join(self.bucket.objects[s.name] for s in sources)


class FakeBucket:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def blob(self, name: str) -> FakeBlob:
        return FakeBlob(self, name)


@pytest.fixture
def bucket(settings, monkeypatch):
    settings.OBJECT_STORE_BUCKET = "knxt-ai-interview"
    settings.OBJECT_STORE_PREFIX = "aicoach"
    fake = FakeBucket()
    monkeypatch.setattr(object_store, "_bucket", lambda name: fake)
    return fake


def test_write_read_delete_in_the_bucket(bucket):
    object_store.write_bytes("resume/u1/cv.pdf", b"%PDF")
    assert bucket.objects == {"aicoach/resume/u1/cv.pdf": b"%PDF"}
    assert object_store.exists("resume/u1/cv.pdf")
    assert object_store.read_bytes("resume/u1/cv.pdf") == b"%PDF"
    object_store.delete("resume/u1/cv.pdf")
    object_store.delete("resume/u1/cv.pdf")  # already gone: no error
    assert not object_store.exists("resume/u1/cv.pdf")
    with pytest.raises(NotFound):
        object_store.read_bytes("resume/u1/cv.pdf")


def test_recording_pieces_are_composed_in_order(bucket):
    for piece in (b"one-", b"two-", b"three"):
        object_store.append_bytes("recording/s1/full.webm", piece)
    assert object_store.read_bytes("recording/s1/full.webm") == b"one-two-three"
    assert list(bucket.objects) == ["aicoach/recording/s1/full.webm"]  # no leftover pieces


def test_keys_outside_the_kinds_are_refused(bucket):
    with pytest.raises(ValidationFailed):
        object_store.write_bytes("secrets/x", b"")
    with pytest.raises(ValidationFailed):
        object_store.write_bytes("resume/../x", b"")
