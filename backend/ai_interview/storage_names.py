"""Names of an interview's stored files (platform_core/storage/naming.py): company_role_kind_date_ref.ext.

AI Interview sessions have a role but no company, so they are filed under "practice". All of one interview's files
(recording, transcript, report, proctoring report) share the date (when it started) and ref (its id).
"""

from __future__ import annotations

from ai_interview.models import InterviewSession
from platform_core.storage.naming import NO_COMPANY, object_key


def session_key(session: InterviewSession, kind: str, ext: str) -> str:
    return object_key(kind, session.user_id, company=NO_COMPANY, role=session.role,
                      at=session.started_at or session.created_at, ref_id=session.pk, ext=ext)
