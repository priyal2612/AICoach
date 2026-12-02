"""Keeps the original resume file a person uploads, in GCS: resume/<user>/<company>_<role>_resume_<date>_<ref>.<ext>.

Its text is still extracted and saved where it is used (an interview's resume_text, a profile); this is the
original, for a person to look at. Erasure deletes the owner's whole resume/<user>/ folder.
"""

from __future__ import annotations

import uuid
from pathlib import PurePath
from uuid import UUID

from platform_core.storage import object_store
from platform_core.storage.naming import object_key

TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "doc": "application/msword",
    "txt": "text/plain; charset=utf-8",
}


def keep(owner: UUID | str, filename: str, data: bytes, *, company: str = "", role: str = "") -> str:
    ext = PurePath(filename or "").suffix.lstrip(".").lower()
    ext = ext if ext in TYPES else "bin"
    key = object_key("resume", owner, company=company, role=role, at=None, ref_id=uuid.uuid4(), ext=ext)
    return object_store.write_bytes(key, data, TYPES.get(ext, "application/octet-stream"))
