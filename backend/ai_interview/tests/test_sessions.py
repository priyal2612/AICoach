"""AI Interview end to end on the offline fake provider: the lifecycle, both modes, practice vs assessment, credits,
idempotency, stale turns, cancel_turn, checkpoint recovery, expiry, the report and interview.completed."""

from __future__ import annotations

import uuid
from datetime import timedelta
from unittest import mock

from django.utils import timezone

from ai_interview import public
from ai_interview.application import session_service
from ai_interview.domain.entities import CreateInterview, InterviewConfig
from ai_interview.models import InterviewSession, Report, SessionEvent, Turn
from platform_core.messaging.events import subscribe
from platform_core.models import GraphCheckpoint, OutboxEvent
from platform_core.testing import ApiTestCase
from standalone.models import QuotaLedger

LONG = "I built a Django API for 300 users, added caching that cut latency by 40 percent, and wrote tests for it."
COMPLETED: list[dict] = []


@subscribe("interview.completed")
def _record(payload: dict) -> None:
    COMPLETED.append(payload)


class InterviewTestCase(ApiTestCase):
    def create(self, consents=("ai_processing",), key=None, **config):
        body = {"config": {"role": "Backend Developer", **config}, "consents": list(consents)}
        return self.post("interview/sessions", body, HTTP_IDEMPOTENCY_KEY=key or uuid.uuid4().hex)

    def answer(self, sid, turn_id, key=None, **body):
        return self.post(f"interview/sessions/{sid}/answers", {"turn_id": turn_id, **body},
                         HTTP_IDEMPOTENCY_KEY=key or uuid.uuid4().hex)


class ConversationalTests(InterviewTestCase):
    def test_text_interview_runs_to_a_report_and_publishes_completed(self):
        COMPLETED.clear()
        s = self.create(question_limit=3).json()
        self.assertEqual(s["status"], "ready")
        s = self.post(f"interview/sessions/{s['id']}/start").json()
        self.assertEqual(s["status"], "awaiting_answer")
        q = s["current_question"]
        self.assertTrue(q["question"])
        answered = 0
        while q:
            r = self.answer(s["id"], q["turn_id"], text=LONG).json()
            answered += 1
            self.assertIsNotNone(r["feedback"], "practice shows feedback after each answer")
            q = r["next_question"]
        self.assertTrue(r["done"])
        self.assertEqual(answered, 3)
        report = self.get(f"interview/sessions/{s['id']}/report").json()
        self.assertEqual(report["status"], "ready")
        self.assertEqual(set(report["dimensions"]), {"technical_depth", "problem_solving", "communication",
                                                     "evidence", "relevance", "role_fit"})
        session = InterviewSession.objects.get(pk=s["id"])
        self.assertEqual((session.status, session.credit_settled), ("completed", "committed"))
        self.assertEqual([p["session_id"] for p in COMPLETED], [s["id"]])
        self.assertEqual(OutboxEvent.objects.get(name="interview.completed").status, "delivered")
        path = [e.to_status for e in SessionEvent.objects.filter(session=session).order_by("created_at")]
        self.assertEqual(path[:3], ["ready", "active", "awaiting_answer"])
        self.assertEqual(path[-3:], ["completing", "report_generating", "completed"])

    def test_vague_answer_gets_one_follow_up(self):
        s = self.post(f"interview/sessions/{self.create(question_limit=5).json()['id']}/start").json()
        r = self.answer(s["id"], s["current_question"]["turn_id"], text="I did some stuff.").json()
        self.assertEqual(r["next_question"]["kind"], "follow_up")
        r = self.answer(s["id"], r["next_question"]["turn_id"], text="Still vague.").json()
        self.assertEqual(r["next_question"]["kind"], "follow_up")
        r = self.answer(s["id"], r["next_question"]["turn_id"], text="Still vague.").json()
        self.assertEqual(r["next_question"]["kind"], "question", "never more than two follow-ups on one topic")

    def test_the_question_limit_counts_follow_ups(self):
        s = self.post(f"interview/sessions/{self.create(question_limit=3).json()['id']}/start").json()
        r, asked = {"next_question": s["current_question"], "done": False}, 0
        while not r["done"]:
            r = self.answer(s["id"], r["next_question"]["turn_id"], text="I did some stuff.").json()  # always vague
            asked += 1
        self.assertEqual(asked, 3, "3 chosen = 3 asked, follow-ups included")
        self.assertEqual(r["session"]["answered"], 3)

    def test_the_interviewer_wraps_up_early_only_after_enough_questions(self):
        from unittest import mock

        from ai_interview.modes.conversational import answer_evaluator
        real = answer_evaluator.evaluate

        def wrap_up(*a, **k):
            return real(*a, **k).model_copy(update={"next_move": "wrap_up"})

        s = self.post(f"interview/sessions/{self.create(question_limit=6).json()['id']}/start").json()
        with mock.patch.object(answer_evaluator, "evaluate", side_effect=wrap_up):
            r = {"next_question": s["current_question"], "done": False}
            answered = 0
            while not r["done"]:
                r = self.answer(s["id"], r["next_question"]["turn_id"], text=LONG).json()
                answered += 1
        self.assertEqual(answered, 4, "6 planned: may end after max(3, 60 %) = 4")

    def test_assessment_hides_feedback_until_the_report(self):
        s = self.post(f"interview/sessions/{self.create(purpose='assessment').json()['id']}/start").json()
        r = self.answer(s["id"], s["current_question"]["turn_id"], text=LONG).json()
        self.assertIsNone(r["feedback"])
        self.assertEqual(self.post(f"interview/sessions/{s['id']}/pause").status_code, 409)

    def test_same_answer_key_replays_and_stale_turn_is_rejected(self):
        s = self.post(f"interview/sessions/{self.create().json()['id']}/start").json()
        first = s["current_question"]["turn_id"]
        r1 = self.answer(s["id"], first, key="answer-key-1", text=LONG).json()
        r2 = self.answer(s["id"], first, key="answer-key-1", text=LONG).json()
        self.assertEqual(r1["next_question"]["turn_id"], r2["next_question"]["turn_id"])
        self.assertEqual(Turn.objects.filter(session_id=s["id"]).count(), 2)
        stale = self.answer(s["id"], first, key="answer-key-2", text="another")
        self.assertEqual((stale.status_code, stale.json()["reason"]), (409, "stale_turn"))

    def test_cancel_turn_reopens_the_previous_question(self):
        s = self.post(f"interview/sessions/{self.create().json()['id']}/start").json()
        first = s["current_question"]["turn_id"]
        r = self.answer(s["id"], first, text=LONG).json()
        second = r["next_question"]["turn_id"]
        out = self.post(f"interview/sessions/{s['id']}/turns/{second}/cancel").json()
        self.assertEqual(out["session"]["current_question"]["turn_id"], first)
        self.assertEqual(Turn.objects.get(pk=second).status, "cancelled")
        r = self.answer(s["id"], first, text=LONG + " And I also mentored two juniors.").json()
        self.assertNotEqual(r["next_question"]["turn_id"], second)
        self.assertGreater(r["next_question"]["n"], Turn.objects.get(pk=second).n)

    def test_lost_checkpoint_is_rebuilt_from_the_rows(self):
        s = self.post(f"interview/sessions/{self.create().json()['id']}/start").json()
        GraphCheckpoint.objects.all().delete()
        r = self.answer(s["id"], s["current_question"]["turn_id"], text=LONG)
        self.assertEqual(r.status_code, 200, r.content)
        self.assertTrue(r.json()["next_question"])

    def test_model_failure_keeps_the_answer_and_a_retry_resumes(self):
        from platform_core.llm import gateway

        s = self.post(f"interview/sessions/{self.create().json()['id']}/start").json()
        turn = s["current_question"]["turn_id"]
        with mock.patch("platform_core.llm.gateway.generate", side_effect=gateway.AIUnavailable()):
            failed = self.answer(s["id"], turn, key="retry-key-01", text=LONG)
        self.assertEqual(failed.status_code, 503)
        self.assertEqual(InterviewSession.objects.get(pk=s["id"]).status, "evaluating")
        ok = self.answer(s["id"], turn, key="retry-key-01", text=LONG)
        self.assertEqual(ok.status_code, 200, ok.content)
        self.assertTrue(ok.json()["next_question"])


class CreateTests(InterviewTestCase):
    def test_create_is_idempotent_and_holds_credits_once(self):
        a = self.create(key="create-key-1", interaction_channel="voice").json()
        b = self.create(key="create-key-1", interaction_channel="voice").json()
        self.assertEqual(a["id"], b["id"])
        self.assertEqual(a["credits"], 2)
        self.assertEqual(QuotaLedger.objects.filter(feature="interview").count(), 1)

    def test_invalid_combinations_are_refused(self):
        self.assertEqual(self.create(assessment_mode="mcq", interaction_channel="voice").status_code, 400)
        self.assertEqual(self.create(interviewer_visual="talking_avatar").status_code, 400)  # not built yet
        self.assertEqual(self.create(proctoring_enabled=True).status_code, 400)  # practice can't be proctored
        self.assertEqual(self.create(assessment_mode="coding").status_code, 501)

    def test_missing_consent_blocks_start(self):
        s = self.create(consents=(), interaction_channel="voice", recording_enabled=True).json()
        self.assertEqual((s["status"], s["missing_consents"]), ("configured", ["ai_processing", "recording"]))
        self.assertEqual(self.post(f"interview/sessions/{s['id']}/start").status_code, 409)
        s = self.post(f"interview/sessions/{s['id']}/consents", {"granted": ["ai_processing", "recording"]}).json()
        self.assertEqual(s["status"], "ready")

    def test_cancel_before_any_answer_releases_the_credit(self):
        s = self.post(f"interview/sessions/{self.create().json()['id']}/start").json()
        self.post(f"interview/sessions/{s['id']}/cancel")
        self.assertEqual(InterviewSession.objects.get(pk=s["id"]).credit_settled, "released")
        self.assertEqual(QuotaLedger.objects.get().status, "released")

    def test_other_candidates_cannot_see_a_session(self):
        sid = self.create().json()["id"]
        other = self.client_for(self.ravi)
        self.assertEqual(other.get(f"/api/v1/interview/sessions/{sid}").status_code, 404)


class McqTests(InterviewTestCase):
    def run_mcq(self, purpose):
        s = self.create(assessment_mode="mcq", purpose=purpose, topics=["sql"], question_limit=5).json()
        s = self.post(f"interview/sessions/{s['id']}/start").json()
        results = []
        q = s["current_question"]
        while q:
            self.assertEqual(len(q["options"]), 4)
            r = self.answer(s["id"], q["turn_id"], option=0).json()
            results.append(r)
            q = r["next_question"]
        return s["id"], results

    def test_practice_shows_explanations_and_scores_deterministically(self):
        sid, results = self.run_mcq("practice")
        self.assertEqual(len(results), 5)
        self.assertTrue(all(r["feedback"]["explanation"] for r in results))
        report = Report.objects.get(session_id=sid)
        self.assertEqual(report.rubric_version, "mcq-v1")
        self.assertEqual(len(report.per_question), 5)

    def test_assessment_is_timed_and_hides_feedback(self):
        sid, results = self.run_mcq("assessment")
        self.assertTrue(all(r["feedback"] is None for r in results))
        session = InterviewSession.objects.get(pk=sid)
        self.assertIsNotNone(session.deadline_at)
        self.assertTrue(all(t.deadline_at for t in session.turns.all()))

    def test_late_answer_counts_as_timed_out(self):
        s = self.create(assessment_mode="mcq", purpose="assessment", topics=["python"]).json()
        s = self.post(f"interview/sessions/{s['id']}/start").json()
        q = s["current_question"]
        Turn.objects.filter(pk=q["turn_id"]).update(deadline_at=timezone.now() - timedelta(minutes=5))
        self.answer(s["id"], q["turn_id"], option=1)
        self.assertEqual(Turn.objects.get(pk=q["turn_id"]).status, "timed_out")

    def test_unknown_topic_generates_unreviewed_questions(self):
        s = self.create(assessment_mode="mcq", topics=["rust"]).json()
        s = self.post(f"interview/sessions/{s['id']}/start").json()
        self.assertIn("[rust]", s["current_question"]["question"])


class ExpiryTests(InterviewTestCase):
    def test_sweeper_expires_unstarted_and_completes_idle_sessions(self):
        unstarted = self.create().json()["id"]
        started = self.post(f"interview/sessions/{self.create().json()['id']}/start").json()
        self.answer(started["id"], started["current_question"]["turn_id"], text=LONG)
        later = timezone.now() + timedelta(hours=3)
        self.assertEqual(session_service.expire_stale(later), 2)
        self.assertEqual(InterviewSession.objects.get(pk=unstarted).status, "expired")
        self.assertEqual(InterviewSession.objects.get(pk=started["id"]).status, "completed")


class PublicInterfaceTests(InterviewTestCase):
    def test_coach_and_ui_reach_the_same_use_cases(self):
        actor = self.actor()
        view = public.create_interview(actor, CreateInterview(
            config=InterviewConfig(role="Data Analyst", question_limit=3), idempotency_key="coach-launch-1",
            consents=["ai_processing"], source="coach", source_ref="coach_conversation:abc"))
        view = public.start_interview(actor, view.id)
        ui = self.get(f"interview/sessions/{view.id}").json()
        self.assertEqual((ui["source"], ui["current_question"]["turn_id"]),
                         ("coach", str(view.current_question.turn_id)))
        self.assertIsNone(public.get_report_summary(actor, view.id))
