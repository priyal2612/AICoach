# End-to-end examples

Each example is covered by an automated test (named in brackets) on the offline provider.

## 1. MCQ assessment (direct entry) [`McqTests.test_assessment_is_timed_and_hides_feedback`]

1. `/interview`: MCQ test, assessment, topics `sql`, 10 questions; agree to AI processing → `POST sessions`
   (Idempotency-Key) → `ready`, 1 credit held.
2. Start → `active`; deadline = 10 × 75 s + 60 s. MCQ graph `select`: reviewed bank item, level from seniority,
   75 s per question → turn saved, `awaiting_answer`, graph paused at `wait_for_answer`.
3. Each answer: row locked, deadline checked (late → `timed_out`), `evaluating`, graph resumes from the turn's
   checkpoint → `score` (deterministic) → next level (±1) → `select` … No feedback is returned (assessment).
4. Last answer (or time up) → `finish` → `completing` (credit committed) → `report_generating` → background report
   (deterministic, per-topic) → `completed` → `interview.completed`.

## 2. Typed mock interview, practice [`ConversationalTests.test_text_interview_runs_to_a_report_and_publishes_completed`]

1. Create (conversational, text, practice, 3 questions) → start: `plan` (model, cut to 3) → `ask` (model) → wait.
2. Answer → `evaluate` (model: score 83, no follow-up) → `followup_selector`: next → `advance` → `ask`… Practice:
   the feedback comes back with the next question.
3. A vague answer → the evaluator suggests a follow-up → selector allows one per topic → `ask_follow_up`
   [`test_vague_answer_gets_one_follow_up`].
4. After the last topic → report (model proposes rubric scores; overall computed in code) → `interview.completed`.

## 3. Voice interview with barge-in [`VoiceTests`, `RecordingTests` in `ai_interview/tests/test_voice_proctoring.py`]

1. Create (voice, practice, recording + consent) → start (question 1 generated) → the candidate presses Start and
   allows the microphone; recording pieces go to `recordings/chunks` every 5 s.
2. The page fetches `turns/<q1>/speech` (Sarvam TTS; 204 → the browser's voice) and plays it.
3. Candidate answers; the page detects the 1.2 s pause and posts the WAV to `voice/answers` (idempotency key);
   the API transcribes it and runs the same answer use case as a typed answer → question 2.
4. Question 2 starts playing; 2 s in, the candidate keeps talking about question 1 → the page stops the audio and
   calls `turns/<q2>/cancel` → question 1 reopens; what they say next answers it, AI Interview re-evaluates from
   question 1's checkpoint and asks a new question (q2 is never asked again).
5. Tab closed mid-interview → the session idles; reopening the page and pressing Start asks the current question.
6. Completion → report; the last recording pieces are accepted for 2 minutes; links only via audited signed URLs.

## 4. Video interview, assessment, proctored [`ProctoringTests.test_signals_become_review_flags_for_a_human`]

1. Create (video, assessment, proctoring + recording; consents: AI processing, recording, proctoring). The
   interviewer is voice-only; the candidate's camera stays in the browser (preview + consented recording).
2. Same conversational engine as example 3; feedback hidden until the report.
3. Browser batches signals (tab hidden ×4) → `left_the_page` flag (`open`) - no effect on scores.
4. A reviewer (staff) opens the queue (audited), reads the raw events, dismisses with a note (audited).
5. Camera fails or the network is weak → camera unpublished, audio continues, `camera_off` signal recorded.

## 5. Coding round

Not available: `create` with `assessment_mode=coding` returns 501. Design: `execution/coding_sandbox/README.md`.

## 6. Coach → Interview hand-off [`InterviewHandoffTests.test_review_then_mock_interview_is_confirmed_launched_and_summarised`]

1. "Review my resume and conduct a backend mock interview" → router: sequential
   `[resume_checker, interview_launch]`.
2. `resume_checker`: deterministic checks + model review → score anchored, unsupported rewrite flagged.
3. `propose_launch`: `preview(config)` → 1 credit, needs `ai_processing` → `InterviewLaunch` (proposed) → graph
   paused; reply = check + confirmation card. Nothing created yet.
4. Confirm without consent → 400 (checked before resuming). Confirm with consent → graph resumes → `launch` →
   `ai_interview.public.create_interview(source="coach", idempotency_key="coach-launch-<id>")` → `ready`.
5. Candidate opens `/interview/sessions/<id>` (standalone UI), runs it; report ready → `interview.completed` →
   Coach handler fetches `ReportSummary`, stores it, posts "Your Backend Developer interview is done - 82/100…".
