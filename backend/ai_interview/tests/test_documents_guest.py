"""The POC's guest sign-in, and the resume / job description a candidate uploads for an interview."""

from __future__ import annotations

import io
import uuid

from rest_framework.test import APIClient

from ai_interview.models import InterviewSession
from ai_interview.tools.context_tools import candidate_context
from platform_core.testing import ApiTestCase
from standalone.models import Profile

RESUME = ("Asha Verma - Backend Developer. Built a Django REST API for 300 field staff at Acme, added a Redis cache "
          "that cut report latency by 40 percent, wrote pytest suites and moved deployments to Docker. Skills: "
          "Python, Django, PostgreSQL, Redis, Docker, Git.")


def upload(text: str, name: str = "resume.txt") -> io.BytesIO:
    f = io.BytesIO(text.encode())
    f.name = name
    return f


class GuestTests(ApiTestCase):
    def test_the_guest_is_created_on_first_use(self):
        guest = APIClient()
        guest.credentials(HTTP_X_USER_ID="guest")
        self.assertEqual(guest.get("/api/v1/interview/sessions").status_code, 200)
        self.assertEqual(Profile.objects.get(user__username="guest").plan, "pro")
        self.assertEqual(guest.get("/api/v1/interview/sessions").status_code, 200)  # the same guest next time

    def test_other_unknown_users_are_still_refused(self):
        stranger = APIClient()
        stranger.credentials(HTTP_X_USER_ID="mallory")
        self.assertIn(stranger.get("/api/v1/interview/sessions").status_code, (401, 403))


class DocumentTests(ApiTestCase):
    def test_a_resume_file_becomes_text(self):
        r = self.c.post("/api/v1/interview/documents", {"file": upload(RESUME), "kind": "resume"}, format="multipart")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Redis cache", r.json()["text"])
        self.assertEqual(r.json()["kind"], "resume")

    def test_unreadable_files_are_explained(self):
        r = self.c.post("/api/v1/interview/documents", {"file": upload("x", "photo.png"), "kind": "jd"},
                        format="multipart")
        self.assertEqual(r.status_code, 400)
        self.assertIn("PDF, DOCX or TXT", r.json()["detail"])

    def test_the_resume_and_jd_reach_the_interviewer_as_data(self):
        body = {"config": {"role": "Backend Developer", "resume_text": RESUME,
                           "jd_text": "Backend Developer. Must have Python, Django and REST APIs."},
                "consents": ["ai_processing"]}
        sid = self.post("interview/sessions", body, HTTP_IDEMPOTENCY_KEY=uuid.uuid4().hex).json()["id"]
        ctx = candidate_context(InterviewSession.objects.get(pk=sid))
        self.assertIn("Redis cache", ctx["resume"])
        self.assertIn("Must have Python", ctx["job_description"])
        self.assertEqual(self.get(f"interview/sessions/{sid}").json()["config"]["resume_text"], RESUME)


class AddedQuestionTests(ApiTestCase):
    def start(self, **config):
        body = {"config": {"role": "Backend Developer", **config}, "consents": ["ai_processing"]}
        sid = self.post("interview/sessions", body, HTTP_IDEMPOTENCY_KEY=uuid.uuid4().hex).json()["id"]
        return self.post(f"interview/sessions/{sid}/start").json()

    def run_through(self, s, text="I built a Django API for 300 users and cut latency by 40 percent with caching."):
        asked, r = [s["current_question"]], {"next_question": s["current_question"], "done": False}
        while not r["done"]:
            r = self.post(f"interview/sessions/{s['id']}/answers",
                          {"turn_id": r["next_question"]["turn_id"], "text": text},
                          HTTP_IDEMPOTENCY_KEY=uuid.uuid4().hex).json()
            if r["next_question"]:
                asked.append(r["next_question"])
        return asked

    def test_added_questions_are_asked_word_for_word_after_the_planned_ones(self):
        extra = ["Why do you want to join our payments team?", "What is your notice period?"]
        asked = self.run_through(self.start(question_limit=2, custom_questions=extra))
        self.assertEqual([q["question"] for q in asked[-2:]], extra)
        self.assertEqual(len(asked), 4, "2 planned + 2 added")

    def test_added_questions_survive_an_early_wrap_up(self):
        from unittest import mock

        from ai_interview.modes.conversational import answer_evaluator
        real = answer_evaluator.evaluate

        def wrap_up(*a, **k):
            return real(*a, **k).model_copy(update={"next_move": "wrap_up"})

        with mock.patch.object(answer_evaluator, "evaluate", side_effect=wrap_up):
            asked = self.run_through(self.start(question_limit=6, custom_questions=["What is your notice period?"]))
        self.assertEqual(asked[-1]["question"], "What is your notice period?")

    def test_there_is_no_upper_limit_on_questions(self):
        s = self.start(question_limit=40)
        self.assertEqual(s["question_limit"], 40)
        self.assertEqual(len(InterviewSession.objects.get(pk=s["id"]).plan), 40)
