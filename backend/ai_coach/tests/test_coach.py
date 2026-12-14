"""AI Coach on the offline fake provider: routing modes, capabilities and their validators, the confirmed hand-off
to the AI Interview service (mocked: no network in tests), and its signed interview.completed webhook coming back."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import override_settings

from ai_coach.integrations.interview_client import InterviewUnavailable, Launch
from ai_coach.models import InterviewLaunch, InterviewSummary, Message, ResumeDraft, Roadmap
from ai_coach.orchestration import router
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
        r = self.say("Make a roadmap for SQL with 5 hours a week and give me interview questions for data analyst")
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


class FakeInterviewService:
    def __init__(self) -> None:
        self.started: list[dict] = []

    def start(self, request, *, candidate, resume_text="", metadata=None):
        self.started.append({"request": request, "candidate": candidate, "metadata": metadata})
        return Launch(interview_id="iv_0123456789abcdef", join_url="https://interview.test/i/iv_0123456789abcdef.s",
                      status="created")


def signed(body: dict, secret: str = "hook-secret") -> tuple[bytes, str]:  # noqa: S107
    raw = json.dumps(body).encode()
    t = int(time.time())
    return raw, f"t={t},v1=" + hmac.new(secret.encode(), f"{t}.".encode() + raw, hashlib.sha256).hexdigest()


@override_settings(AI_COACH_INTERVIEW_WEBHOOK_SECRET="hook-secret")
class InterviewHandoffTests(CoachTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.service = FakeInterviewService()
        patcher = mock.patch("ai_coach.application.interview_launcher.client", return_value=self.service)
        patcher.start()
        self.addCleanup(patcher.stop)

    def decide(self, launch, accept=True):
        return self.post(f"coach/conversations/{self.cid}/launches/{launch}", {"accept": accept})

    def webhook(self, body, secret="hook-secret"):  # noqa: S107
        raw, sig = signed(body, secret)
        return self.client.post("/api/v1/coach/interview-webhook", raw, content_type="application/json",
                                HTTP_X_AI_INTERVIEW_SIGNATURE=sig)

    def completed(self, **meta):
        return {"event": "interview.completed", "interview_id": "iv_0123456789abcdef",
                "data": {"interview_id": "iv_0123456789abcdef", "role": "Backend Developer", "mock": True,
                         "metadata": {"source": "coach", "user_id": str(self.asha.pk),
                                      "coach_conversation": self.cid, **meta},
                         "report": {"overall": 72.5, "strengths": ["clear structure"],
                                    "improvements": ["add measurable results"], "practice_topics": ["caching"]}}}

    def test_review_then_mock_interview_is_confirmed_launched_and_summarised(self):
        r = self.say("Review my resume and conduct a backend mock interview")
        self.assertEqual((r["mode"], r["capabilities"]), ("sequential", ["resume_checker", "interview_launch"]))
        self.assertEqual([c["type"] for c in r["cards"]], ["resume_check", "interview_confirmation"])
        self.assertEqual(self.service.started, [], "nothing is created before the candidate confirms")
        launch = r["awaiting_confirmation"]
        ok = self.decide(launch).json()
        card = ok["cards"][0]["data"]
        self.assertEqual(card["url"], "https://interview.test/i/iv_0123456789abcdef.s")
        sent = self.service.started[0]
        self.assertEqual((sent["request"].role, sent["request"].mock), ("Backend Developer", True))
        self.assertEqual(sent["metadata"]["coach_conversation"], self.cid)
        self.assertEqual(InterviewLaunch.objects.get(pk=launch).session_id, "iv_0123456789abcdef")
        self.assertEqual(self.decide(launch).status_code, 409)

        # the candidate takes the interview in the service; its webhook brings the summary back to this chat
        self.assertEqual(self.webhook(self.completed()).status_code, 204)
        self.assertEqual(self.webhook(self.completed()).status_code, 204)  # redelivered: no second message
        summary = InterviewSummary.objects.get(session_id="iv_0123456789abcdef")
        self.assertEqual((str(summary.conversation_id), summary.overall), (self.cid, 72.5))
        last = Message.objects.filter(conversation_id=self.cid).last()
        self.assertEqual(last.cards[0]["type"], "interview_summary")
        self.assertIn("interview is done", last.content)
        self.assertEqual(Message.objects.filter(content__contains="interview is done").count(), 1)

    def test_webhook_needs_a_valid_signature(self):
        self.assertEqual(self.webhook(self.completed(), secret="wrong").status_code, 401)
        self.assertFalse(InterviewSummary.objects.exists())

    def test_webhook_cannot_post_into_another_candidates_conversation(self):
        theirs = self.client_for(self.ravi).post("/api/v1/coach/conversations", {}, format="json").json()["id"]
        self.webhook(self.completed(coach_conversation=theirs))
        self.assertIsNone(InterviewSummary.objects.get().conversation_id)
        self.assertFalse(Message.objects.filter(conversation_id=theirs).exists())

    def test_declining_creates_nothing(self):
        r = self.say("Start a voice interview for Data Analyst")
        out = self.decide(r["awaiting_confirmation"], accept=False).json()
        self.assertIn("haven't set anything up", out["text"])
        self.assertEqual(self.service.started, [])
        self.assertEqual(InterviewLaunch.objects.get().status, "declined")

    def test_a_new_message_closes_an_open_proposal(self):
        r = self.say("Start a mock interview for Data Analyst")
        self.say("Actually, what should I learn first?")
        self.assertEqual(InterviewLaunch.objects.get(pk=r["awaiting_confirmation"]).status, "declined")

    def test_service_down_is_explained_not_launched(self):
        r = self.say("Start a mock interview for Data Analyst")
        with mock.patch.object(self.service, "start", side_effect=InterviewUnavailable("connection refused")):
            out = self.decide(r["awaiting_confirmation"]).json()
        self.assertIn("couldn't create the interview", out["text"])
        self.assertEqual(InterviewLaunch.objects.get().status, "failed")


class ScopeTests(CoachTestCase):
    def test_drafts_never_leave_the_candidates_scope(self):
        self.post("coach/resume/drafts", {"mode": "improve"})
        other = self.client_for(self.ravi).get("/api/v1/coach/resume/drafts").json()
        self.assertEqual(other, [])
        d = ResumeDraft.objects.first()
        self.assertEqual(self.client_for(self.ravi).get(f"/api/v1/coach/resume/drafts/{d.pk}/export").status_code,
                         404)
