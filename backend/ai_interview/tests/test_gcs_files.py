"""Stored files: GCS only (never local disk), named company_role_kind_date_ref, written when an interview finishes,
and erased with the person."""

from __future__ import annotations

import io
import re
from datetime import datetime
from pathlib import Path

import pytest
from django.conf import settings
from django.test import override_settings

from ai_interview import erasers
from ai_interview.models import InterviewSession
from ai_interview.tests.test_documents_guest import RESUME
from ai_interview.tests.test_report_checks import GOOD, ReportTestCase
from platform_core.storage import naming, object_store
from platform_core.storage.object_store import StorageNotConfigured

NAME = re.compile(r"^(\w+)/([0-9a-f-]+)/practice_backend-developer_\1_\d{8}-\d{4}_[0-9a-f]{6}\.\w+$")


def stored() -> list[str]:
    root = Path(settings.OBJECT_STORE_TEST_DIR)
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())


def test_names_follow_company_role_kind_date_ref():
    at = datetime(2026, 12, 2, 15, 30)
    key = naming.object_key("recording", "u1", company="Acme Hospitals", role="Staff Nurse (ICU)", at=at,
                            ref_id="0198-aaaa-bbbb-k3f9a2", ext="webm")
    assert key == "recording/u1/acme-hospitals_staff-nurse-icu_recording_20261202-1530_k3f9a2.webm"
    assert naming.object_key("resume", "u1", company="", role="", at=at, ref_id="abcdef1234", ext="pdf").split("/")[
        -1].startswith("practice_general_resume_")


@override_settings(OBJECT_STORE_BUCKET="", OBJECT_STORE_TEST_DIR="")
def test_without_a_bucket_nothing_is_saved_locally():
    with pytest.raises(StorageNotConfigured):
        object_store.write_bytes("report/u1/x.json", b"{}")


class FinishedInterviewFiles(ReportTestCase):
    def test_transcript_and_report_are_written_with_the_naming_convention(self):
        with self.captureOnCommitCallbacks(execute=True):
            sid, _ = self.run_interview([GOOD, GOOD])
        keys = [k for k in stored() if sid.replace("-", "")[-6:] in k]
        kinds = {k.split("/", 1)[0] for k in keys}
        self.assertEqual(kinds, {"transcript", "report"})
        for k in keys:
            self.assertRegex(k, NAME)
        transcript = object_store.read_bytes(next(k for k in keys if k.startswith("transcript/"))).decode()
        self.assertIn("Interviewer:", transcript)
        self.assertIn("Redis caching", transcript)

    def test_a_resume_upload_keeps_the_file_and_erasure_removes_everything(self):
        f = io.BytesIO(RESUME.encode())
        f.name = "cv.txt"
        r = self.c.post("/api/v1/interview/documents", {"file": f, "kind": "resume", "role": "Backend Developer"},
                        format="multipart")
        self.assertEqual(r.status_code, 200)
        key = r.json()["stored"]
        self.assertRegex(key, NAME)
        self.assertTrue(object_store.exists(key))
        with self.captureOnCommitCallbacks(execute=True):
            self.run_interview([GOOD])
        user = InterviewSession.objects.first().user_id
        result = erasers.erase(user)
        self.assertGreaterEqual(result["stored_files"], 3)
        self.assertFalse([k for k in stored() if f"/{user}/" in k])
