"""The v2 report: per-answer reviews, fixed checks, scores computed by code, job-description coverage."""

from __future__ import annotations

import uuid
from unittest import mock

from ai_interview.evaluation import answer_review, scoring_service, signals
from ai_interview.evaluation.schemas import AnswerReview
from ai_interview.models import Report, Turn
from platform_core.testing import ApiTestCase

GOOD = ("I designed a Django REST API for 300 field staff, added Redis caching that cut latency by 40 percent, "
        "and wrote tests so the team could ship weekly without regressions.")


class ReportTestCase(ApiTestCase):
    def run_interview(self, answers, **config):
        body = {"config": {"role": "Backend Developer", "question_limit": len(answers), **config},
                "consents": ["ai_processing"]}
        sid = self.post("interview/sessions", body, HTTP_IDEMPOTENCY_KEY=uuid.uuid4().hex).json()["id"]
        q = self.post(f"interview/sessions/{sid}/start").json()["current_question"]
        for text in answers:
            r = self.post(f"interview/sessions/{sid}/answers", {"turn_id": q["turn_id"], "text": text},
                          HTTP_IDEMPOTENCY_KEY=uuid.uuid4().hex).json()
            q = r["next_question"]
            if r["done"]:
                break
        return sid, self.get(f"interview/sessions/{sid}/report").json()


class ReportTests(ReportTestCase):
    def test_every_answer_is_reviewed_and_checked(self):
        _, report = self.run_interview([GOOD, GOOD, GOOD])
        self.assertEqual(report["rubric_version"], "conversational-v2")
        q = report["per_question"][0]
        self.assertEqual(q["review"]["addressed"], "fully")
        self.assertTrue(q["checks"]["has_metrics"])
        self.assertIn(q["review"]["evidence_quote"].lower(), GOOD.lower())
        self.assertEqual(report["checks"]["answered"], 3)
        self.assertIn(report["readiness"], ("Strong", "Ready with polish", "Getting there", "Not ready yet"))
        self.assertEqual(report["confidence"], "normal")

    def test_the_overall_score_is_code_computed_not_the_models(self):
        _, report = self.run_interview([GOOD, GOOD, GOOD])
        _, overall = scoring_service.weighted_overall(report["dimensions"], "conversational_v2")
        self.assertEqual(report["overall"], overall)

    def test_off_topic_answers_count_as_zero_for_relevance(self):
        # the off-topic answer doesn't use one of the 3 questions, so it takes 4 answers to finish
        _, report = self.run_interview([GOOD, "haha just a joke lol", GOOD, GOOD], question_limit=3)
        self.assertEqual(report["checks"]["off_topic_answers"], 1)
        off = next(q for q in report["per_question"] if q["checks"]["off_topic"])
        self.assertEqual((off["score"], off["review"]), (0.0, None))
        self.assertLess(report["dimensions"]["relevance"], 100)

    def test_job_description_coverage_drives_role_fit(self):
        _, report = self.run_interview([GOOD, GOOD, GOOD], jd_text="Backend Developer. Python and REST APIs.")
        self.assertEqual([c["status"] for c in report["jd_coverage"]], ["shown", "partly"])
        self.assertEqual(report["dimensions"]["role_fit"], 75.0)
        _, without = self.run_interview([GOOD, GOOD, GOOD])
        self.assertEqual(without["jd_coverage"], [])

    def test_few_answers_mean_low_confidence(self):
        _, report = self.run_interview([GOOD])
        self.assertEqual(report["confidence"], "low")
        self.assertTrue(any("Low confidence" in n for n in report["checks"]["score_notes"]))

    def test_a_quote_the_candidate_never_said_is_dropped(self):
        made_up = AnswerReview(addressed="fully", kind="technical", correctness=80, depth=80, reasoning=80,
                               structure=80, evidence=80, clarity=80, evidence_quote="I led a team of 50")
        sid, _ = self.run_interview([GOOD])
        turn = Turn.objects.filter(session_id=sid).order_by("n").first()
        with mock.patch("platform_core.llm.gateway.generate", return_value=made_up):
            out = answer_review.review(self.actor(), turn.session, turn, [])
        self.assertEqual(out.evidence_quote, "")
        self.assertTrue(Report.objects.filter(session_id=sid).exists())


class SignalTests(ApiTestCase):
    def test_the_fixed_checks(self):
        t = Turn(answer="Um, basically I think maybe we, like, built it. Not sure.", kind="question")
        c = signals.answer_checks(t)
        self.assertTrue(c["too_short"])
        self.assertFalse(c["has_metrics"])
        self.assertGreater(c["filler_rate"], 0.2)
        self.assertGreaterEqual(c["hedges"], 2)
        self.assertTrue(signals.answer_checks(Turn(answer="Cut p95 latency by 40% for 2 million users.",
                                                   kind="question"))["has_metrics"])


class NoiseTests(ReportTestCase):
    def test_background_voices_get_a_quiet_please_not_a_warning_and_no_score(self):
        body = {"config": {"role": "Backend Developer", "question_limit": 1}, "consents": ["ai_processing"]}
        sid = self.post("interview/sessions", body, HTTP_IDEMPOTENCY_KEY=uuid.uuid4().hex).json()["id"]
        q = self.post(f"interview/sessions/{sid}/start").json()["current_question"]
        r = self.post(f"interview/sessions/{sid}/answers", {"turn_id": q["turn_id"], "text": "the tv is on, someone else"},
                      HTTP_IDEMPOTENCY_KEY=uuid.uuid4().hex).json()
        again = r["next_question"]
        self.assertIn("other voices", again["notice"])
        self.assertEqual(again["question"], q["question"])
        self.post(f"interview/sessions/{sid}/end")
        report = self.get(f"interview/sessions/{sid}/report").json()
        self.assertIsNone(report["overall"])
        self.assertEqual(report["readiness"], "Not enough to assess")
        self.assertEqual(report["checks"]["background_noise"], 1)
