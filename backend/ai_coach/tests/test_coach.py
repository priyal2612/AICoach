"""AI Coach on the offline fake provider: routing modes, capabilities and their validators, the confirmed hand-off
to AI Interview, and the interview.completed summary coming back."""

from __future__ import annotations

import uuid
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import override_settings

from ai_coach.models import InterviewLaunch, InterviewSummary, Message, ResumeDraft, Roadmap
from ai_coach.orchestration import router
from ai_interview.models import InterviewSession
from platform_core.testing import ApiTestCase
from standalone.models import Profile

LONG = "I built a Django API for 300 users, added caching that cut latency by 40 percent, and wrote tests for it."


class CoachTestCase(ApiTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.cid = self.post("coach/conversations").json()["id"]

    def say(self, text, key=None, cid=None):
        r = self.post(f"coach/conversations/{cid or self.cid}/messages", {"text": text},
                      **({"HTTP_IDEMPOTENCY_KEY": key} if key else {}))
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()


class RoutingTests(CoachTestCase):
    def test_guidance_uses_its_tools_and_answers(self):
        r = self.say("What should I focus on this month?")
        self.assertEqual((r["mode"], r["capabilities"]), ("single", ["guidance"]))
        self.assertIn("Next step", r["text"])

    def test_roadmap_is_scheduled_and_links_only_catalog_resources(self):
        r = self.say("I want to learn Python, 4 hours a week")
        card = next(c for c in r["cards"] if c["type"] == "roadmap")["data"]
        self.assertEqual([s["weeks"] for s in card["steps"]], [[1, 2], [3, 5], [6, 9]])
        urls = {res["url"] for s in card["steps"] for res in s["resources"]}
        self.assertTrue(urls)
        self.assertTrue(all("python.org" in u or "cs50" in u or "kaggle" in u or "realpython" in u
                            or "roadmap.sh" in u for u in urls))

    def test_missing_role_asks_instead_of_guessing(self):
        newbie = get_user_model().objects.create(username="newbie")
        Profile.objects.create(user=newbie)
        c = self.client_for(newbie)
        cid = c.post("/api/v1/coach/conversations", {}, format="json").json()["id"]
        r = c.post(f"/api/v1/coach/conversations/{cid}/messages", {"text": "Start a mock interview"},
                   format="json").json()
        self.assertEqual(r["mode"], "clarify")
        self.assertIn("Which role", r["text"])
        self.assertFalse(InterviewLaunch.objects.exists())

    def test_independent_capabilities_run_in_parallel(self):
        calls = []

        def fake_run(state, config, step):
            calls.append(step["capability"])
            return {"capability": step["capability"], "status": "done", "text": step["capability"], "cards": [],
                    "data": {}}

        with mock.patch("ai_coach.orchestration.nodes._run", side_effect=fake_run):
            r = self.say("Make a roadmap for SQL and give me interview questions for data analyst")
        self.assertEqual(r["mode"], "parallel")
        self.assertEqual(sorted(calls), ["interview_qna", "roadmap"])

    @override_settings(AI_COACH_MAX_PARALLEL=1)
    def test_parallel_falls_back_to_sequential_when_disabled(self):
        r = self.say("Make a roadmap for SQL and give me interview questions for data analyst")
        self.assertEqual(r["mode"], "sequential")
        self.assertEqual({c["type"] for c in r["cards"]}, {"roadmap", "qna"})

    def test_same_message_key_returns_the_same_reply(self):
        a = self.say("What should I focus on?", key="msg-key-0001")
        b = self.say("What should I focus on?", key="msg-key-0001")
        self.assertEqual(a["message_id"], b["message_id"])
        self.assertEqual(Message.objects.filter(role="user").count(), 1)


class RouterPolicyTests(ApiTestCase):
    def plan(self, mode, *caps):
        return router.RoutePlan(mode=mode, steps=[router.PlanStep(capability=c) for c in caps])

    def test_dependent_steps_never_run_in_parallel_and_follow_their_inputs(self):
        out = router.validate(self.plan("parallel", "resume_builder", "resume_checker"))
        self.assertEqual(out["mode"], "sequential")
        self.assertEqual([s["capability"] for s in out["steps"]], ["resume_checker", "resume_builder"])

    def test_launch_is_never_parallel_and_steps_are_capped(self):
        out = router.validate(self.plan("parallel", "roadmap", "interview_launch"))
        self.assertEqual(out["mode"], "sequential")
        out = router.validate(self.plan("sequential", "guidance", "roadmap", "interview_qna", "resume_checker"))
        self.assertEqual(len(out["steps"]), 3)


class CapabilityValidatorTests(CoachTestCase):
    def test_resume_builder_removes_invented_numbers(self):
        r = self.post("coach/resume/drafts", {"mode": "build", "target_role": "Backend Developer", "facts": {
            "full_name": "Asha Verma", "experience": "Software Engineer at Acme (2023-2025). Built REST APIs.",
            "education": "B.Tech", "skills": "Python, Django"}}).json()
        self.assertIn("[add number]", r["markdown"])
        self.assertNotIn("team of 12", r["markdown"])
        self.assertIn("number 12", r["unverified"])
        export = self.c.get(f"/api/v1/coach/resume/drafts/{r['id']}/export")
        self.assertTrue(export.content.startswith(b"PK"))

    def test_resume_check_flags_unsupported_rewrites_and_anchors_the_score(self):
        r = self.post("coach/resume/checks", {"target": "Backend Developer"}).json()
        flagged = [s for s in r["suggestions"] if s.get("flag")]
        self.assertEqual(flagged[0]["unsupported"], ["number 5000"])
        self.assertLessEqual(r["score"], 100)

    def test_capabilities_draw_their_own_credits(self):
        Profile.objects.filter(user=self.asha).update(plan="free")
        for _ in range(3):
            self.assertEqual(self.post("coach/roadmaps", {"goal": "SQL"}).status_code, 201)
        self.assertEqual(self.post("coach/roadmaps", {"goal": "SQL"}).status_code, 402)
        self.assertEqual(Roadmap.objects.count(), 3)


class InterviewHandoffTests(CoachTestCase):
    def test_review_then_mock_interview_is_confirmed_launched_and_summarised(self):
        r = self.say("Review my resume and conduct a backend mock interview")
        self.assertEqual((r["mode"], r["capabilities"]), ("sequential", ["resume_checker", "interview_launch"]))
        self.assertEqual([c["type"] for c in r["cards"]], ["resume_check", "interview_confirmation"])
        self.assertTrue(r["awaiting_confirmation"])
        self.assertFalse(InterviewSession.objects.exists(), "nothing is created before the candidate confirms")
        launch = r["awaiting_confirmation"]
        bad = self.post(f"coach/conversations/{self.cid}/launches/{launch}", {"accept": True, "consents": []})
        self.assertEqual(bad.status_code, 400)
        ok = self.post(f"coach/conversations/{self.cid}/launches/{launch}",
                       {"accept": True, "consents": ["ai_processing"]}).json()
        card = ok["cards"][0]["data"]
        session = InterviewSession.objects.get(pk=card["session_id"])
        self.assertEqual((session.source, session.status, session.role), ("coach", "ready", "Backend Developer"))
        self.assertEqual(session.source_ref, f"coach_conversation:{self.cid}")
        again = self.post(f"coach/conversations/{self.cid}/launches/{launch}", {"accept": True,
                                                                                "consents": ["ai_processing"]})
        self.assertEqual(again.status_code, 409)

        # the candidate takes the interview in AI Interview; the summary comes back to this conversation
        s = self.post(f"interview/sessions/{session.pk}/start").json()
        q = s["current_question"]
        while q:
            q = self.post(f"interview/sessions/{session.pk}/answers", {"turn_id": q["turn_id"], "text": LONG},
                          HTTP_IDEMPOTENCY_KEY=uuid.uuid4().hex).json()["next_question"]
        summary = InterviewSummary.objects.get(session_id=session.pk)
        self.assertEqual(str(summary.conversation_id), self.cid)
        last = Message.objects.filter(conversation_id=self.cid).last()
        self.assertEqual(last.cards[0]["type"], "interview_summary")
        self.assertIn("interview is done", last.content)

    def test_declining_creates_nothing(self):
        r = self.say("Start a voice interview for Data Analyst")
        out = self.post(f"coach/conversations/{self.cid}/launches/{r['awaiting_confirmation']}",
                        {"accept": False}).json()
        self.assertIn("haven't set anything up", out["text"])
        self.assertFalse(InterviewSession.objects.exists())
        self.assertEqual(InterviewLaunch.objects.get().status, "declined")

    def test_a_new_message_closes_an_open_proposal(self):
        r = self.say("Start a mock interview for Data Analyst")
        self.say("Actually, what should I learn first?")
        self.assertEqual(InterviewLaunch.objects.get(pk=r["awaiting_confirmation"]).status, "declined")

    def test_unavailable_interview_type_is_explained_not_launched(self):
        r = self.say("Give me a voice MCQ quiz for Python")
        self.assertIn("can't set up", r["text"])
        self.assertIsNone(r["awaiting_confirmation"])

    def test_drafts_never_leave_the_candidates_scope(self):
        self.post("coach/resume/drafts", {"mode": "improve"})
        other = self.client_for(self.ravi).get("/api/v1/coach/resume/drafts").json()
        self.assertEqual(other, [])
        d = ResumeDraft.objects.first()
        self.assertEqual(self.client_for(self.ravi).get(f"/api/v1/coach/resume/drafts/{d.pk}/export").status_code,
                         404)
