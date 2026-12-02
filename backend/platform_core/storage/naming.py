"""How stored files are named: `<kind>/<owner>/<company>_<role>_<kind>_<YYYYMMDD-HHMM>_<ref>.<ext>`.

    acme_staff-nurse_recording_20261202-1530_k3f9a2.webm
    practice_backend-engineer_transcript_20261202-1530_k3f9a2.txt

Everything for one interview shares company, role, date and ref, so its files sort together; the owner folder lets
erasure remove all of a person's files at once. Names carry no candidate personal data. Interviews without a company
(practice in AI Interview) use "practice".
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from uuid import UUID

from django.utils import timezone

NO_COMPANY = "practice"
NO_ROLE = "general"
MAX_PART = 40


def slug(text: str, fallback: str) -> str:
    """'Staff Nurse (ICU)' -> 'staff-nurse-icu'."""
    plain = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")[:MAX_PART].strip("-")
    return s or fallback


def ref(value: UUID | str) -> str:
    """A short id for the name: the last 6 hex digits (a UUIDv7's first digits are its time, the same for a batch)."""
    return str(value).replace("-", "")[-6:]


def object_key(kind: str, owner: UUID | str, *, company: str, role: str, at: datetime | None, ref_id: UUID | str,
               ext: str) -> str:
    at = at or timezone.now()
    when = (timezone.localtime(at) if timezone.is_aware(at) else at).strftime("%Y%m%d-%H%M")
    name = f"{slug(company, NO_COMPANY)}_{slug(role, NO_ROLE)}_{kind}_{when}_{ref(ref_id)}.{ext.lstrip('.')}"
    return f"{kind}/{owner}/{name}"
