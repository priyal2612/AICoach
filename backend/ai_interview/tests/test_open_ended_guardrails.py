"""Open-ended interviews (no question count: only the candidate ends them) and the off-topic guardrail."""

from __future__ import annotations

import uuid

from ai_interview.models import InterviewSession, Report, Turn
from ai_interview.modes.conversational import planner
from ai_interview.modes.conversational.graph import WARNINGS
from platform_core.testing import ApiTestCase

GOOD = "I built a Django API for 300 users and cut latency by 40 percent with Redis caching and better indexes."


class OpenEndedTestCase(ApiTestCase):
    def start(self, **config):
        body = {"config": {"role": "Backend Developer", **config}, "consents": ["ai_processing"]}
        sid = self.post("interview/sessions", body, HTTP_IDEMPOTENCY_KEY=uuid.uuid4().hex).json()["id"]
        return self.post(f"interview/sessions/{sid}/start").json()

    def answer(self, sid, turn_id, text=GOOD):
        return self.post(f"interview/sessions/{sid}/answers", {"turn_id": turn_id, "text": text},
                         HTTP_IDEMPOTENCY_KEY=uuid.uuid4().hex).json()


class OpenEndedTests(OpenEndedTestCase):
    def test_it_keeps_going_past_the_plan_until_the_candidate_ends_it(self):
        s = self.start(open_ended=True)
        q = s["current_question"]
        for _ in range(planner.BATCH + 3):  # past the first batch of planned topics
            r = self.answer(s["id"], q["turn_id"])
            self.assertFalse(r["done"])
            q = r["next_question"]
        self.assertGreater(len(InterviewSession.objects.get(pk=s["id"]).plan), planner.BATCH)
        ended = self.post(f"interview/sessions/{s['id']}/end").json()
        self.assertIn(ended["status"], ("report_generating", "completed"))
        self.assertTrue(InterviewSession.objects.get(pk=s["id"]).events.filter(reason="ended by the candidate").exists())
        self.assertTrue(Report.objects.filter(session_id=s["id"]).exists())
        self.assertEqual(Turn.objects.get(pk=q["turn_id"]).status, "skipped")  # the question left open

    def test_the_interviewer_never_wraps_up_an_open_ended_interview(self):
        from unittest import mock

        from ai_interview.modes.conversational import answer_evaluator
        real = answer_evaluator.evaluate

        def wrap_up(*a, **k):
            return real(*a, **k).model_copy(update={"next_move": "wrap_up"})

        s = self.start(open_ended=True)
        q = s["current_question"]
        with mock.patch.object(answer_evaluator, "evaluate", side_effect=wrap_up):
            for _ in range(6):
                r = self.answer(s["id"], q["turn_id"])
                self.assertFalse(r["done"])
                q = r["next_question"]

    def test_ending_before_answering_cancels_and_releases_the_credit(self):
        s = self.start(open_ended=True)
        ended = self.post(f"interview/sessions/{s['id']}/end").json()
        self.assertEqual(ended["status"], "cancelled")
        self.assertEqual(InterviewSession.objects.get(pk=s["id"]).credit_settled, "released")

    def test_a_limited_interview_still_ends_by_itself(self):
        s = self.start(question_limit=1)
        self.assertTrue(self.answer(s["id"], s["current_question"]["turn_id"])["done"])


class GuardrailTests(OpenEndedTestCase):
    def test_joking_around_gets_a_warning_and_the_same_question_again(self):
        s = self.start(open_ended=True)
        q = s["current_question"]
        r = self.answer(s["id"], q["turn_id"], "haha this is a joke, I like banana")
        again = r["next_question"]
        self.assertEqual(again["question"], q["question"])
        self.assertEqual(again["notice"], WARNINGS[0])
        self.assertTrue(again["spoken_text"].startswith(WARNINGS[0]))
        r = self.answer(s["id"], again["turn_id"], "lol another joke")
        self.assertEqual(r["next_question"]["notice"], WARNINGS[1], "firmer the second time")
        r = self.answer(s["id"], r["next_question"]["turn_id"])  # a real answer moves on
        self.assertEqual(r["next_question"]["notice"], "")
        self.assertNotEqual(r["next_question"]["question"], q["question"])

    def test_off_topic_answers_do_not_use_up_a_limited_interview(self):
        s = self.start(question_limit=1)
        r = self.answer(s["id"], s["current_question"]["turn_id"], "haha joke")
        self.assertFalse(r["done"])
        self.assertTrue(self.answer(s["id"], r["next_question"]["turn_id"])["done"])


class FastStartTests(OpenEndedTestCase):
    def test_start_asks_a_fixed_introduction_without_waiting_for_the_plan(self):
        from unittest import mock

        with mock.patch.object(planner, "fill") as fill:  # the background plan hasn't run yet
            s = self.start(open_ended=True)
        self.assertIn("quick introduction", s["current_question"]["question"])
        self.assertIn("Backend Developer", s["current_question"]["question"])
        self.assertIn(planner.PENDING, InterviewSession.objects.get(pk=s["id"]).plan)
        fill.assert_called_once()
        # the candidate answers before the background plan finished: the next step plans right away
        r = self.answer(s["id"], s["current_question"]["turn_id"])
        self.assertNotIn(planner.PENDING, InterviewSession.objects.get(pk=s["id"]).plan)
        self.assertNotIn("quick introduction", r["next_question"]["question"])

    def test_the_plan_is_filled_in_the_background(self):
        s = self.start(question_limit=3)  # inline background mode in tests: filled at once
        plan = InterviewSession.objects.get(pk=s["id"]).plan
        self.assertEqual(plan[0], planner.WARMUP)
        self.assertNotIn(planner.PENDING, plan)
        self.assertEqual(len(plan), 3)
