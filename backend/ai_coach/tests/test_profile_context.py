"""The Coach answers from the candidate's own profile and resume: the facts it reads, what it never sends to a model,
the chat grounding its answer, and the knxt adapter (its own profile only, never a borrowed system actor)."""

from __future__ import annotations

import sys
import types
from types import SimpleNamespace
from unittest import mock

from ai_coach.tests.test_coach import CoachTestCase
from platform_core.host import profiles, resume_parse
from platform_core.host.context import get_resume, get_snapshot
from platform_core.testing import ApiTestCase
from standalone.models import Profile

RESUME = """Meera Iyer
Professional Summary
Product designer, 6 years, fintech and food delivery. CTC: 28 LPA
Work Experience
Senior Product Designer at Swiggy (Jan 2022 - Present)
- Led the redesign of checkout; ran weekly crits for 4 designers.
- Mentored two junior designers.
Product Designer, Razorpay | 2019 - 2021
• Designed the payment links flow.
Projects
Design system audit
- Audited 120 components and cut them to 70.
Certifications
Google UX Design Certificate, Coursera (2020)
Education
B.Des, NID
Contact: meera@example.com, +91 98765 43210
"""


class ResumeParseTests(ApiTestCase):
    def test_reads_roles_projects_and_certifications(self):
        out = resume_parse.parse(RESUME)
        self.assertIn("Product designer, 6 years", out["about"])
        first, second = out["experience"]
        self.assertEqual((first["title"], first["org"], first["start"], first["current"]),
                         ("Senior Product Designer", "Swiggy", "Jan 2022", True))
        self.assertIn("ran weekly crits", first["summary"])
        self.assertEqual((second["title"], second["org"], second["start"], second["end"]),
                         ("Product Designer", "Razorpay", "2019", "2021"))
        self.assertEqual(out["projects"][0]["title"], "Design system audit")
        self.assertEqual(out["certifications"][0]["org"], "Coursera")

    def test_name_and_contact_lines_are_dropped(self):
        text = resume_parse.strip_identity(RESUME)
        self.assertNotIn("Meera Iyer", text)
        self.assertNotIn("meera@example.com", text)
        self.assertNotIn("98765", text)
        self.assertIn("Swiggy", text)


class SnapshotTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        p = Profile.objects.get(user=self.asha)
        p.resume_text = RESUME
        p.save()

    def test_the_snapshot_carries_what_they_have_done(self):
        snap = get_snapshot(self.actor())
        self.assertTrue(snap["has_resume"])
        self.assertEqual([e["org"] for e in snap["experience"]], ["Swiggy", "Razorpay"])
        self.assertEqual(snap["projects"][0]["title"], "Design system audit")
        self.assertNotIn("28 LPA", snap["about"])  # pay never reaches a model

    def test_the_resume_for_a_model_has_no_identity_or_pay(self):
        text = get_resume(self.actor())
        for secret in ("Meera Iyer", "meera@example.com", "98765", "28 LPA"):
            self.assertNotIn(secret, text)
        self.assertIn("payment links flow", text)

    def test_no_profile_is_an_empty_snapshot(self):
        Profile.objects.filter(user=self.asha).delete()
        snap = get_snapshot(self.actor())
        self.assertEqual((snap["experience"], snap["has_resume"]), ([], False))


class ChatGroundingTests(CoachTestCase):
    def test_guidance_answers_from_their_own_roles(self):
        r = self.say("What should I focus on this month?")
        self.assertIn("Software Engineer at Acme Pvt Ltd", r["text"])  # from the seeded resume

    def test_guidance_says_when_the_profile_is_thin(self):
        p = Profile.objects.get(user=self.asha)
        p.resume_text = ""
        p.save()
        r = self.say("What should I focus on this month?")
        self.assertIn("doesn't list past roles", r["text"])

    def test_the_agent_can_read_the_resume(self):
        from ai_coach.capabilities.guidance import tools

        out = tools.executor(self.actor())("get_resume", {})
        self.assertIn("Acme Pvt Ltd", out["resume"])
        self.assertNotIn("asha@example.com", out["resume"])
        self.assertNotIn("Asha Verma", out["resume"])


def _item(**kw):
    base = {"title": "", "org": "", "start": None, "end": None, "current": False, "description": None,
            "level": None, "issued": None, "expires": None}
    return SimpleNamespace(**{**base, **kw})


DOC = SimpleNamespace(
    intro=SimpleNamespace(headline="Design lead in the making", location="Bengaluru", company="Swiggy"),
    about="I design payments.",
    sections={
        "experience": [_item(title="Senior Product Designer", org="Swiggy", start="2022-01", current=True,
                             description="Led checkout redesign.")],
        "projects": [_item(title="Design system audit", description="Cut 120 components to 70.")],
        "certifications": [_item(title="UX Certificate", org="Google", issued="2020-05")],
        "education": [_item(title="B.Des", org="NID")],
        "skills": [_item(title="Figma", level="Advanced")],
    })


class KnxtAdapterTests(ApiTestCase):
    def knxt(self, public):
        pkg, sub = types.ModuleType("knxt"), types.ModuleType("knxt.profiles")
        sub.public = public
        return mock.patch.dict(sys.modules, {"knxt": pkg, "knxt.profiles": sub, "knxt.profiles.public": public})

    def test_reads_the_members_own_document(self):
        public = types.ModuleType("knxt.profiles.public")
        public.own_profile_document = mock.Mock(return_value=DOC)
        with self.knxt(public), mock.patch("platform_core.host.profiles.on_knxt", return_value=True):
            snap = profiles.get_snapshot(self.actor())
        public.own_profile_document.assert_called_once_with(self.actor())
        self.assertEqual((snap.experience[0].org, snap.experience[0].summary), ("Swiggy", "Led checkout redesign."))
        self.assertEqual(snap.projects[0].title, "Design system audit")
        self.assertEqual((snap.certifications[0].org, snap.certifications[0].start), ("Google", "2020-05"))
        self.assertEqual((snap.about, snap.skills[0].level), ("I design payments.", "advanced"))
        self.assertEqual((snap.career_stage, snap.current_company), ("experienced", "Swiggy"))

    def test_without_the_contract_it_runs_with_no_profile_and_borrows_nothing(self):
        public = types.ModuleType("knxt.profiles.public")
        public.profile_documents = mock.Mock()  # the search-index read: never used by the Coach
        with self.knxt(public), mock.patch("platform_core.host.profiles.on_knxt", return_value=True):
            snap = profiles.get_snapshot(self.actor())
        public.profile_documents.assert_not_called()
        self.assertEqual(snap.experience, [])


FRESHER_RESUME = """Rahul Nair
Summary
Final-year computer science student looking for a backend developer role. I enjoy building APIs and small tools.
Projects
Campus canteen ordering app
- Django REST API with JWT login, used by 200 students during the fest.
Library seat booking bot
- A Telegram bot in Python backed by PostgreSQL.
Education
B.Tech Computer Science, VIT, 2026
Skills
Python, Django, SQL, Git
"""


class ProfileSetupTests(CoachTestCase):
    """The Profile page's API (/api/v1/host/profile): stage, resume upload, and the Coach using both."""

    def upload(self, text, name="resume.txt"):
        from django.core.files.uploadedfile import SimpleUploadedFile

        return self.c.post("/api/v1/host/profile/resume", {"file": SimpleUploadedFile(name, text.encode())},
                           format="multipart")

    def fresh(self):
        Profile.objects.filter(user=self.asha).update(
            resume_text="", experience=[], projects=[], current_role="", current_company="", career_stage="",
            headline="", education="", skills=[])

    def test_a_fresher_uploads_a_resume_and_the_form_is_prefilled(self):
        self.fresh()
        r = self.upload(FRESHER_RESUME)
        self.assertEqual(r.status_code, 200, r.content)
        body = r.json()
        self.assertEqual(body["profile"]["career_stage"], "fresher")
        self.assertIn("projects", body["filled"])
        self.assertEqual(body["profile"]["projects"][0]["title"], "Campus canteen ordering app")
        self.assertTrue(body["profile"]["has_resume"] and body["profile"]["complete"])
        self.assertIn("django", body["skills_found"])

    def test_the_coach_answers_a_fresher_as_a_fresher(self):
        self.fresh()
        self.upload(FRESHER_RESUME)
        r = self.say("How do I get my first backend job?")
        self.assertIn("As a fresher, lead with your Campus canteen ordering app project", r["text"])

    def test_an_upload_never_replaces_what_they_entered(self):
        self.c.put("/api/v1/host/profile", {"career_stage": "experienced", "experience": [
            {"title": "Data Analyst", "org": "Insight Co", "start": "2022", "current": True}]}, format="json")
        body = self.upload(FRESHER_RESUME).json()
        self.assertEqual(body["profile"]["career_stage"], "experienced")
        self.assertEqual(body["profile"]["experience"][0]["org"], "Insight Co")

    def test_saving_the_form_keeps_the_resume(self):
        self.upload(FRESHER_RESUME)
        r = self.c.put("/api/v1/host/profile", {"target_role": "Backend Developer"}, format="json").json()
        self.assertTrue(r["has_resume"])
        self.assertEqual(r["target_role"], "Backend Developer")

    def test_an_experienced_profile_entered_by_hand_reaches_the_coach(self):
        self.fresh()
        self.c.put("/api/v1/host/profile", {
            "career_stage": "experienced", "current_role": "QA Engineer", "current_company": "Zeta",
            "years_experience": 3, "target_role": "SDET",
            "experience": [{"title": "QA Engineer", "org": "Zeta", "start": "2022", "current": True,
                            "summary": "Automated 400 API tests with pytest."}]}, format="json")
        snap = get_snapshot(self.actor())
        self.assertEqual((snap["career_stage"], snap["current_company"]), ("experienced", "Zeta"))
        self.assertIn("400 API tests", snap["experience"][0]["summary"])
        self.assertIn("QA Engineer at Zeta", self.say("What should I focus on?")["text"])

    def test_bad_input_is_refused(self):
        r = self.c.put("/api/v1/host/profile", {"career_stage": "ceo", "years_experience": -1}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.upload("too short", name="r.txt").status_code, 400)
        self.assertEqual(self.upload(FRESHER_RESUME, name="r.exe").status_code, 400)

    def test_removing_the_resume_keeps_the_form(self):
        self.fresh()
        self.upload(FRESHER_RESUME)
        r = self.c.delete("/api/v1/host/profile/resume").json()
        self.assertFalse(r["has_resume"])
        self.assertEqual(r["projects"][0]["title"], "Campus canteen ordering app")
