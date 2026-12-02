"""Voice and video interviews straight through the API (spoken answers, the interviewer's speech, browser-made
recordings) and consent-based proctoring. Offline: the fake speech provider transcribes every answer the same way
and has no voice (speech endpoints answer 204)."""

from __future__ import annotations

import io
import uuid
import wave
from datetime import timedelta

from django.utils import timezone

from ai_interview.application import recording_service
from ai_interview.models import InterviewSession, ProctoringEvent, Recording, ReviewFlag, Turn
from ai_interview.proctoring import review_service
from platform_core.models import AccessAudit
from platform_core.storage import object_store
from platform_core.testing import ApiTestCase


def wav(seconds: float = 1.0) -> io.BytesIO:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\0\0" * int(16000 * seconds))
    buf.seek(0)
    buf.name = "answer.wav"
    return buf


class VoiceTestCase(ApiTestCase):
    def session(self, consents=("ai_processing",), **config):
        body = {"config": {"role": "Backend Developer", **config}, "consents": list(consents)}
        sid = self.post("interview/sessions", body, HTTP_IDEMPOTENCY_KEY=uuid.uuid4().hex).json()["id"]
        return self.post(f"interview/sessions/{sid}/start").json()

    def speak_answer(self, sid, turn_id, key=None, **extra):
        body = {"audio": wav(), "turn_id": turn_id, **extra}
        if extra.get("final"):
            body.pop("audio")
        return self.c.post(f"/api/v1/interview/sessions/{sid}/voice/answers", body,
                           format="multipart", HTTP_IDEMPOTENCY_KEY=key or uuid.uuid4().hex)

    def hearing(self, text):
        from unittest import mock
        return mock.patch("ai_interview.media.speech.transcribe", return_value=text)

    def chunk(self, sid, seq, data=b"piece"):
        f = io.BytesIO(data)
        f.name = "chunk.webm"
        return self.c.post(f"/api/v1/interview/sessions/{sid}/recordings/chunks", {"chunk": f, "seq": seq},
                           format="multipart")


class VoiceTests(VoiceTestCase):
    def test_a_spoken_answer_is_transcribed_and_answers_the_current_question(self):
        s = self.session(interaction_channel="voice")
        q = s["current_question"]
        r = self.speak_answer(s["id"], q["turn_id"], key="voice-answer-1").json()
        self.assertIn("REST API", r["heard"])
        self.assertEqual(Turn.objects.get(pk=q["turn_id"]).answer, r["heard"])
        self.assertEqual(r["result"]["next_question"]["n"], 2)
        again = self.speak_answer(s["id"], q["turn_id"], key="voice-answer-1").json()  # a retried upload
        self.assertEqual(again["result"]["next_question"]["turn_id"], r["result"]["next_question"]["turn_id"])

    def test_mid_thought_pause_keeps_listening_then_the_whole_answer_counts(self):
        s = self.session(interaction_channel="voice")
        q = s["current_question"]["turn_id"]
        with self.hearing("There were two parts to it. First we profiled the slow queries and"):
            r = self.speak_answer(s["id"], q).json()
        self.assertEqual((r["status"], r["result"]), ("listening", None))
        self.assertEqual(Turn.objects.get(pk=q).status, "asked")
        with self.hearing("then added an index, which cut latency from 2 seconds to 200 ms."):
            r = self.speak_answer(s["id"], q, so_far=r["so_far"]).json()
        self.assertEqual(r["status"], "answered")
        self.assertIn("profiled the slow queries and then added an index", Turn.objects.get(pk=q).answer)

    def test_asking_for_time_or_a_repeat_is_not_an_answer(self):
        s = self.session(interaction_channel="voice")
        q = s["current_question"]["turn_id"]
        with self.hearing("Hmm, let me think for a moment."):
            r = self.speak_answer(s["id"], q).json()
        self.assertEqual((r["status"], r["say"], r["so_far"]), ("waiting", "Sure, take your time.", ""))
        with self.hearing("Sorry, can you repeat the question?"):
            r = self.speak_answer(s["id"], q).json()
        self.assertEqual(r["status"], "waiting")
        self.assertIn(s["current_question"]["question"], r["say"])
        self.assertEqual(Turn.objects.get(pk=q).status, "asked")

    def test_going_quiet_after_a_pause_submits_what_was_said(self):
        s = self.session(interaction_channel="voice")
        q = s["current_question"]["turn_id"]
        r = self.speak_answer(s["id"], q, so_far="I built a REST API and", final="1").json()
        self.assertEqual(r["status"], "answered")
        self.assertEqual(Turn.objects.get(pk=q).answer, "I built a REST API and")

    def test_the_last_answer_gets_a_closing_line(self):
        s = self.session(interaction_channel="voice", question_limit=3)
        r = {"result": {"next_question": s["current_question"], "done": False}}
        while not r["result"]["done"]:
            r = self.speak_answer(s["id"], r["result"]["next_question"]["turn_id"]).json()
        self.assertIn("Thank you for your time", r["say"])

    def test_the_interviewer_speaks_english_even_to_hindi_answers(self):
        s = self.session(interaction_channel="voice", language="hi-IN")
        r = self.c.get(f"/api/v1/interview/sessions/{s['id']}/speech/phrases/repeat_offer")
        self.assertEqual(r.json()["say"], "Take your time. Would you like me to repeat the question?")
        self.assertTrue(s["current_question"]["question"].isascii())
        self.assertEqual(self.c.get(f"/api/v1/interview/sessions/{s['id']}/speech/phrases/nope").status_code, 404)

    def test_only_english_and_hindi(self):
        body = {"config": {"role": "x", "language": "ta-IN"}, "consents": ["ai_processing"]}
        self.assertEqual(self.post("interview/sessions", body, HTTP_IDEMPOTENCY_KEY=uuid.uuid4().hex).status_code, 400)
        old = self.session()  # a session made when Telugu/Tamil were offered still lists and opens
        InterviewSession.objects.filter(pk=old["id"]).update(language="te-IN")
        self.assertEqual(self.get("interview/sessions").status_code, 200)
        self.assertEqual(self.get(f"interview/sessions/{old['id']}").json()["config"]["language"], "en-IN")

    def test_the_browser_can_ask_for_audio(self):
        s = self.session(interaction_channel="voice")
        turn = s["current_question"]["turn_id"]
        for path in (f"turns/{turn}/speech", "speech/phrases/repeat_offer"):
            r = self.c.get(f"/api/v1/interview/sessions/{s['id']}/{path}", HTTP_ACCEPT="audio/wav")
            self.assertNotEqual(r.status_code, 406, path)

    def test_the_interviewer_speech_falls_back_to_the_browser_when_there_is_no_voice(self):
        s = self.session(interaction_channel="video")
        r = self.c.get(f"/api/v1/interview/sessions/{s['id']}/turns/{s['current_question']['turn_id']}/speech")
        self.assertEqual(r.status_code, 204)

    def test_typed_interviews_have_no_voice(self):
        s = self.session()
        self.assertEqual(self.speak_answer(s["id"], s["current_question"]["turn_id"]).status_code, 400)

    def test_interrupting_a_new_question_reopens_the_previous_one(self):
        s = self.session(interaction_channel="voice")
        first = s["current_question"]["turn_id"]
        second = self.speak_answer(s["id"], first).json()["result"]["next_question"]["turn_id"]
        out = self.post(f"interview/sessions/{s['id']}/turns/{second}/cancel", {"reason": "barge-in"}).json()
        self.assertEqual(out["session"]["current_question"]["turn_id"], first)


class RecordingTests(VoiceTestCase):
    def recorded(self):
        return self.session(interaction_channel="video", recording_enabled=True,
                            consents=("ai_processing", "recording"))

    def test_pieces_arrive_in_order_and_become_one_recording(self):
        s = self.recorded()
        self.assertEqual(self.chunk(s["id"], 0, b"AAA").json()["chunks"], 1)
        self.assertEqual(self.chunk(s["id"], 0, b"AAA").json()["chunks"], 1)  # a retried piece is ignored
        r = self.chunk(s["id"], 2, b"CCC")
        self.assertEqual((r.status_code, r.json()["reason"]), (409, "out_of_order"))
        self.chunk(s["id"], 1, b"BBB")
        done = self.post(f"interview/sessions/{s['id']}/recordings/finish").json()
        self.assertEqual(done["status"], "ready")
        rec = Recording.objects.get()
        self.assertEqual(object_store.read_bytes(rec.storage_key), b"AAABBB")
        links = self.get(f"interview/sessions/{s['id']}/recordings").json()
        self.assertEqual(self.c.get(links[0]["url"]).content, b"AAABBB")
        self.assertTrue(AccessAudit.objects.filter(action="view_recording").exists())

    def test_no_recording_without_consent(self):
        s = self.session(interaction_channel="video")
        r = self.chunk(s["id"], 0)
        self.assertEqual((r.status_code, r.json()["reason"]), (409, "no_consent"))
        self.assertFalse(Recording.objects.exists())

    def test_withdrawing_consent_deletes_the_recording(self):
        s = self.recorded()
        self.chunk(s["id"], 0, b"AAA")
        key = Recording.objects.get().storage_key
        self.assertEqual(self.c.delete(f"/api/v1/interview/sessions/{s['id']}/recordings").status_code, 204)
        self.assertEqual(Recording.objects.get().status, "deleted")
        self.assertFalse(object_store.exists(key))
        self.assertEqual(self.chunk(s["id"], 1).status_code, 409)

    def test_ending_the_interview_keeps_what_arrived_and_retention_deletes_it(self):
        s = self.recorded()
        self.chunk(s["id"], 0, b"AAA")
        q = s["current_question"]
        self.post(f"interview/sessions/{s['id']}/answers", {"turn_id": q["turn_id"], "text": "an answer"},
                  HTTP_IDEMPOTENCY_KEY=uuid.uuid4().hex)
        from ai_interview.application import session_service
        session_service.complete(self.actor(), InterviewSession.objects.get(pk=s["id"]), reason="test")
        rec = Recording.objects.get()
        self.assertEqual(rec.status, "ready")
        self.assertEqual(self.chunk(s["id"], 1, b"BBB").json()["chunks"], 2)  # the last piece, just after the end
        self.assertEqual(object_store.read_bytes(rec.storage_key), b"AAABBB")
        InterviewSession.objects.filter(pk=s["id"]).update(ended_at=timezone.now() - timedelta(minutes=5))
        self.assertEqual(self.chunk(s["id"], 2).json()["reason"], "not_running")
        Recording.objects.update(expires_at=timezone.now() - timedelta(days=1))
        self.assertEqual(recording_service.delete_expired(), 1)
        self.assertFalse(object_store.exists(rec.storage_key))


class ProctoringTests(VoiceTestCase):
    def proctored(self, consents=("ai_processing", "proctoring")):
        return self.session(interaction_channel="video", purpose="assessment", proctoring_enabled=True,
                            consents=consents)

    def events(self, sid, *kinds, ms=0):
        now = timezone.now().isoformat()
        return self.post(f"interview/sessions/{sid}/proctoring/events",
                         {"events": [{"kind": k, "at": now, "duration_ms": ms} for k in kinds]}).json()

    def test_signals_become_review_flags_for_a_human(self):
        s = self.proctored()
        self.assertEqual(self.events(s["id"], *["tab_hidden"] * 4), {"stored": 4, "flags": 1})
        mine = self.get(f"interview/sessions/{s['id']}/proctoring/events").json()
        self.assertEqual((mine[0]["rule"], mine[0]["status"]), ("left_the_page", "open"))

    def test_review_is_staff_only_and_audited(self):
        s = self.proctored()
        self.events(s["id"], *["paste"] * 2)
        self.assertEqual(self.c.get("/api/v1/interview/review/flags").status_code, 403)
        self.ravi.is_staff = True
        self.ravi.save()
        reviewer = self.client_for(self.ravi)
        queue = reviewer.get("/api/v1/interview/review/flags").json()
        r = reviewer.post(f"/api/v1/interview/review/flags/{queue[0]['id']}",
                          {"decision": "dismissed", "note": "Pasted their own notes; allowed."}, format="json")
        self.assertEqual(r.json()["status"], "dismissed")
        self.assertEqual(set(AccessAudit.objects.values_list("action", flat=True)), {"review_flags",
                                                                                     "review_decision"})

    def test_nothing_is_collected_without_consent(self):
        s = self.proctored()
        InterviewSession.objects.filter(pk=s["id"]).update(proctoring_enabled=False)
        self.assertEqual(self.events(s["id"], "tab_hidden"), {"stored": 0, "flags": 0})

    def test_proctoring_data_expires(self):
        s = self.proctored()
        self.events(s["id"], *["paste"] * 2)
        old = timezone.now() - timedelta(days=60)
        ReviewFlag.objects.update(created_at=old)
        ProctoringEvent.objects.update(created_at=old)
        self.assertEqual(review_service.delete_expired(), 3)


LONG_ANSWER = "I built a Django API for 300 users, added caching that cut latency by 40 percent, and wrote tests."


class ProctoringReportTests(VoiceTestCase):
    """What the candidate sees in their report, and signals that arrive as the interview ends."""

    proctored = ProctoringTests.proctored

    def finish(self, sid):
        q = self.get(f"interview/sessions/{sid}").json()["current_question"]
        while q:
            r = self.post(f"interview/sessions/{sid}/answers", {"turn_id": q["turn_id"], "text": LONG_ANSWER},
                          HTTP_IDEMPOTENCY_KEY=uuid.uuid4().hex).json()
            q = r["next_question"]
        return self.get(f"interview/sessions/{sid}/report").json()

    def timed(self, sid, kind, ms):
        return self.post(f"interview/sessions/{sid}/proctoring/events",
                         {"events": [{"kind": kind, "at": timezone.now().isoformat(), "duration_ms": ms}]}).json()

    def test_one_switch_to_another_window_is_shown_in_the_report(self):
        s = self.proctored()
        self.assertEqual(self.timed(s["id"], "window_blur", 12_000), {"stored": 1, "flags": 0})
        report = self.finish(s["id"])
        p = report["proctoring"]
        self.assertEqual((p["times_away"], p["time_away_ms"]), (1, 12_000))
        self.assertEqual(p["signals"][0]["label"], "Switched to another window or app")
        self.assertEqual(p["flags"], [])  # one short switch is recorded, not flagged for review

    def test_the_last_batch_after_the_final_answer_is_kept(self):
        s = self.proctored()
        self.finish(s["id"])
        self.assertEqual(InterviewSession.objects.get(pk=s["id"]).status, "completed")
        self.assertEqual(self.timed(s["id"], "tab_hidden", 3_000)["stored"], 1)
        report = self.get(f"interview/sessions/{s['id']}/report").json()
        self.assertEqual(report["proctoring"]["times_away"], 1)

    def test_signals_long_after_the_end_are_ignored(self):
        s = self.proctored()
        self.finish(s["id"])
        InterviewSession.objects.filter(pk=s["id"]).update(ended_at=timezone.now() - timedelta(minutes=5))
        self.assertEqual(self.timed(s["id"], "tab_hidden", 3_000)["stored"], 0)

    def test_a_minute_away_or_camera_off_raises_a_flag_shown_in_the_report(self):
        s = self.proctored()
        self.timed(s["id"], "window_blur", 65_000)
        self.timed(s["id"], "camera_off", 70_000)
        report = self.finish(s["id"])
        self.assertEqual({f["rule"] for f in report["proctoring"]["flags"]}, {"left_the_page", "camera_off"})

    def test_face_signals_flag_another_person(self):
        s = self.proctored()
        self.timed(s["id"], "multiple_faces", 2_000)
        self.assertEqual(self.timed(s["id"], "multiple_faces", 2_000)["flags"], 1)

    def test_reports_without_proctoring_have_no_section(self):
        s = self.session(interaction_channel="video", purpose="practice")
        self.assertIsNone(self.finish(s["id"])["proctoring"])


class CameraProctoringTests(VoiceTestCase):
    """Proctoring for any video interview, the browser's camera checks, and the recruiter's PDF report."""

    proctored = ProctoringTests.proctored
    timed = ProctoringReportTests.timed
    finish = ProctoringReportTests.finish

    def create(self, **config):
        body = {"config": {"role": "Backend Developer", **config}, "consents": ["ai_processing", "proctoring"]}
        return self.post("interview/sessions", body, HTTP_IDEMPOTENCY_KEY=uuid.uuid4().hex)

    def recruiter(self):
        self.ravi.is_staff = True
        self.ravi.save()
        return self.client_for(self.ravi)

    def test_any_video_interview_can_be_proctored_but_not_voice_or_typed(self):
        self.assertEqual(self.create(interaction_channel="video", purpose="practice", proctoring_enabled=True)
                         .status_code, 201)
        self.assertEqual(self.create(interaction_channel="voice", purpose="assessment", proctoring_enabled=True)
                         .status_code, 400)
        self.assertEqual(self.create(assessment_mode="mcq", purpose="practice", proctoring_enabled=True)
                         .status_code, 400)  # MCQ tests: assessments only, as before

    def test_a_phone_in_view_is_flagged_once_seen(self):
        s = self.proctored()
        self.assertEqual(self.timed(s["id"], "phone_visible", 2_500), {"stored": 1, "flags": 1})

    def test_a_bookshelf_behind_the_candidate_is_not_flagged_but_books_coming_and_going_are(self):
        s = self.proctored()
        self.assertEqual(self.timed(s["id"], "book_visible", 600_000)["flags"], 0)
        self.assertEqual(self.timed(s["id"], "book_visible", 5_000)["flags"], 1)

    def test_looking_away_now_and_then_is_recorded_not_flagged(self):
        s = self.proctored()
        for _ in range(3):
            self.timed(s["id"], "looking_away", 6_000)
        report = self.finish(s["id"])
        p = report["proctoring"]
        self.assertEqual(p["flags"], [])
        away = next(x for x in p["signals"] if x["kind"] == "looking_away")
        self.assertEqual((away["count"], away["total_ms"], away["label"]), (3, 18_000, "Looked away from the screen"))

    def test_long_looking_away_and_a_second_person_are_flagged(self):
        s = self.proctored()
        self.timed(s["id"], "looking_away", 95_000)
        self.timed(s["id"], "another_person", 3_000)
        self.timed(s["id"], "multiple_faces", 2_000)
        report = self.finish(s["id"])
        self.assertEqual({f["rule"] for f in report["proctoring"]["flags"]}, {"looking_away", "another_person"})

    def test_camera_signals_are_ignored_outside_video(self):
        sid = self.session(assessment_mode="mcq", purpose="assessment", proctoring_enabled=True,
                           consents=("ai_processing", "proctoring"))["id"]
        self.assertEqual(self.timed(sid, "phone_visible", 3_000)["stored"], 0)

    def test_the_recruiter_downloads_a_pdf_report_and_it_is_audited(self):
        s = self.proctored()
        self.timed(s["id"], "phone_visible", 3_000)
        self.timed(s["id"], "window_blur", 8_000)
        self.finish(s["id"])
        url = f"/api/v1/interview/review/sessions/{s['id']}/proctoring-report.pdf"
        self.assertEqual(self.c.get(url).status_code, 403)  # the candidate (or anyone not a reviewer)
        r = self.recruiter().get(url)
        self.assertEqual((r.status_code, r["Content-Type"]), (200, "application/pdf"))
        self.assertTrue(r.content.startswith(b"%PDF"))
        self.assertIn("attachment;", r["Content-Disposition"])
        self.assertIn("proctoring_report", set(AccessAudit.objects.values_list("action", flat=True)))

    def test_the_recruiter_lists_proctored_interviews_only(self):
        s = self.proctored()
        self.session(interaction_channel="video", purpose="practice")  # not proctored
        self.timed(s["id"], "phone_visible", 3_000)
        rows = self.recruiter().get("/api/v1/interview/review/sessions").json()
        self.assertEqual([(r["id"], r["flags"], r["open_flags"]) for r in rows], [(s["id"], 1, 1)])
        self.assertEqual(self.c.get("/api/v1/interview/review/sessions").status_code, 403)

    def test_no_report_for_an_interview_that_was_not_proctored(self):
        s = self.session(interaction_channel="video", purpose="practice")
        url = f"/api/v1/interview/review/sessions/{s['id']}/proctoring-report.pdf"
        self.assertEqual(self.recruiter().get(url).status_code, 404)


class StreamingVoiceTests(VoiceTestCase):
    def test_the_question_streams_as_raw_audio_pieces(self):
        from unittest import mock

        s = self.session(interaction_channel="voice")
        url = f"/api/v1/interview/sessions/{s['id']}/turns/{s['current_question']['turn_id']}/speech/stream"
        self.assertEqual(self.c.get(url, HTTP_ACCEPT="audio/L16").status_code, 204)  # offline: no voice
        with mock.patch("ai_interview.media.speech.stream", return_value=iter([b"\x01\x00", b"\x02\x00"])):
            r = self.c.get(url, HTTP_ACCEPT="audio/L16")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["X-Sample-Rate"], "24000")
        self.assertEqual(b"".join(r.streaming_content), b"\x01\x00\x02\x00")

    def test_an_answer_no_longer_waits_for_the_next_questions_voice(self):
        from unittest import mock

        s = self.session(interaction_channel="voice")
        with mock.patch("ai_interview.media.speech.speak") as speak:
            r = self.speak_answer(s["id"], s["current_question"]["turn_id"]).json()
        self.assertEqual(r["status"], "answered")
        speak.assert_not_called()  # the question is streamed by the page instead


class RecordedLinesTests(VoiceTestCase):
    def setUp(self):
        super().setUp()
        import shutil

        from django.conf import settings
        shutil.rmtree(settings.VOICE_CACHE_DIR, ignore_errors=True)

    def test_the_opening_is_spoken_the_same_way_for_every_role(self):
        from ai_interview.media import speech

        a = self.session(interaction_channel="voice")["current_question"]
        self.assertEqual(a["spoken_text"], speech.OPENING)
        self.assertIn("Backend Developer", a["question"])  # the on-screen text still names the role

    def test_a_fixed_line_is_recorded_once_then_played_from_disk(self):
        from unittest import mock

        from ai_interview.media import speech

        with mock.patch("platform_core.llm.gateway.text_to_speech_stream", return_value=iter([b"\x01\x00\x02\x00"])) as tts:
            first = b"".join(speech.stream(self.actor(), None, speech.OPENING))
        with mock.patch("platform_core.llm.gateway.text_to_speech_stream") as tts_again:
            again = b"".join(speech.stream(self.actor(), None, speech.OPENING))
        self.assertEqual((first, again), (b"\x01\x00\x02\x00", b"\x01\x00\x02\x00"))
        tts.assert_called_once()
        tts_again.assert_not_called()  # served from the recording, no Sarvam call
        self.assertEqual(speech.recorded(speech.OPENING), first)


class TimingTests(VoiceTestCase):
    def test_each_answer_keeps_its_timeline(self):
        from ai_interview.models import Turn

        s = self.session(interaction_channel="voice")
        first = s["current_question"]["turn_id"]
        r = self.speak_answer(s["id"], first).json()
        self.assertGreaterEqual(r["server_ms"], 0)
        t = Turn.objects.get(pk=first).timings
        for k in ("stt_ms", "turn_check_ms", "llm_evaluate_ms", "llm_question_ms", "answer_ms", "server_ms"):
            self.assertIn(k, t, k)
        ok = self.c.post(f"/api/v1/interview/sessions/{s['id']}/turns/{first}/timings",
                         {"silence_ms": 1000, "upload_ms": 120, "first_audio_ms": 380, "total_wait_ms": 4100,
                          "bogus": 5}, format="json")
        self.assertEqual(ok.status_code, 204)
        self.assertEqual(Turn.objects.get(pk=first).timings["browser"],
                         {"silence_ms": 1000, "upload_ms": 120, "first_audio_ms": 380, "total_wait_ms": 4100})

    def test_typed_answers_time_the_model_calls(self):
        from ai_interview.models import Turn

        s = self.session()
        q = s["current_question"]["turn_id"]
        self.post(f"interview/sessions/{s['id']}/answers", {"turn_id": q, "text": "I built a Django API for 300 users."},
                  HTTP_IDEMPOTENCY_KEY=uuid.uuid4().hex)
        self.assertIn("llm_evaluate_ms", Turn.objects.get(pk=q).timings)

    def test_the_timings_command_prints_a_table(self):
        from io import StringIO

        from django.core.management import call_command

        s = self.session(interaction_channel="voice")
        self.speak_answer(s["id"], s["current_question"]["turn_id"])
        out = StringIO()
        call_command("interview_timings", s["id"], stdout=out)
        self.assertIn("llm eval", out.getvalue())
        self.assertIn("TOTAL WAIT", out.getvalue())
