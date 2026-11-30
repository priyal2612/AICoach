# 3. AI Interview

## Module layout (`backend/ai_interview`)

| Folder / file | Responsibility |
| --- | --- |
| `public.py` | the stable interface for the Coach and any other module (DTOs, ActorRef first) |
| `api/` | `session_routes`, `answer_routes`, `report_routes`, `media_routes`, `proctoring_routes`, `schemas` |
| `application/` | `session_service` (create, consents, start, pause/resume, cancel, complete, sweeper), `answer_service` (submit, cancel_turn), `report_service`, `recording_service` |
| `domain/` | `lifecycle` (the transition table), `policies` (valid combinations, visibility, credits, limits), `entities` (contracts), `events` |
| `orchestration/` | `state`, `common_nodes` (ask, wait_for_answer, finish), `graph_factory` (mode → graph, checkpoints, recovery) |
| `modes/conversational/` | `graph`, `planner`, `question_generator`, `answer_evaluator`, `followup_selector`, prompts |
| `modes/mcq/` | `graph`, `question_selector`, `scoring`, `policies` (adaptive level, timers), prompt for bank top-ups |
| `modes/coding/` | contracts and the sandbox interface only (deferred) |
| `evaluation/` | `rubrics/*.json`, `scoring_service` (deterministic), `report_generator`, report prompt |
| `media/` | `speech` (transcribe a spoken answer, voice a question; Sarvam through the AI gateway) |
| `proctoring/` | `consent`, `policies` (what may be observed, rules), `event_ingestion`, `review_flags`, `review_service` |
| `tools/` | `context_tools` (minimal candidate context), `question_bank_tools` (generate + validate MCQ items) |
| root | `models.py`, `repositories.py`, `prompts.py`, `tasks.py`, `erasers.py`, `exporters.py` |

## Configuration dimensions

`{assessment_mode, interaction_channel, purpose, proctoring_enabled, recording_enabled, interviewer_visual}` stay
separate; only these combinations run (`domain/policies.VALID_COMBINATIONS`):

| Mode | Channel | Visual | Purpose | Proctoring | Recording | Credits |
| --- | --- | --- | --- | --- | --- | --- |
| mcq | text | none | practice / assessment | assessment only | - | 1 |
| conversational | text | none | practice / assessment | - | - | 1 |
| conversational | voice | none | practice / assessment | - | yes | 2 |
| conversational | video (candidate camera) | none (interviewer is voice-only) | practice / assessment | assessment only | yes | 3 |
| coding | text | none | - | - | - | unavailable (501) |

Voice and video reuse the conversational engine: video only adds the candidate's camera (recording, proctoring)
and presentation. Visibility by purpose: practice shows feedback/explanations after each answer; assessment shows
nothing until the report and can't be paused. Retries and hints are off in both (no mode needs them yet).

## Lifecycle (`domain/lifecycle.py`)

```mermaid
stateDiagram-v2
  [*] --> configured
  configured --> ready: all required consents
  ready --> active: start (credit already held)
  active --> awaiting_answer: question asked
  awaiting_answer --> evaluating: answer accepted
  evaluating --> awaiting_answer: follow-up / next question
  evaluating --> completing: no more questions / time up
  awaiting_answer --> completing: deadline / idle (with answers)
  completing --> report_generating
  report_generating --> completed: report ready → interview.completed
  active --> paused
  awaiting_answer --> paused
  evaluating --> paused
  paused --> awaiting_answer: resume
  configured --> cancelled
  ready --> cancelled
  awaiting_answer --> cancelled
  configured --> expired: not started in time
  awaiting_answer --> expired: idle, no answers
  evaluating --> failed
  report_generating --> failed: report failed (operator can retry)
```

Every change goes through `transition()`: allowed-transition check, optimistic version bump (stale → 409), a
`SessionEvent` row. Application code owns timers, question limits, follow-up limits, credits and transitions; the
model only proposes questions, follow-ups and evaluations.

### Mode graphs

Conversational (`modes/conversational/graph.py`):
`plan → ask → wait_for_answer ⏸ → evaluate → {follow_up → ask_follow_up | next → advance → ask | complete → finish}`.

MCQ (`modes/mcq/graph.py`): `select → wait_for_answer ⏸ → score → {next → select | complete → finish}`.

| Decision | Who | Where |
| --- | --- | --- |
| Topics to cover | model (once) | `planner.plan` (padded/cut to the limit by code) |
| Wording of the next question, spoken reaction | model | `question_generator` |
| Quick answer score, spoken reaction, suggested next move (follow up / next / wrap up) | model | `answer_evaluator` |
| Follow-up or next or complete | **code** | `followup_selector.choose` (≤ 2 follow-ups per topic, question budget; wrapping up early only after max(3, 60 %) of the planned questions) |
| Voice: has the candidate finished, are they thinking, do they want the question repeated? | model (skipped for long finished answers) | `media/turn_taking.judge` |
| MCQ item, difficulty, score, timeout | **code** | `question_selector`, `policies`, `scoring` (model only tops up an empty bank; items validated, stored unreviewed) |
| Final dimension scores | model proposes | `report_generator`; **code** keeps only rubric dimensions and computes the weighted overall |
| Timers, deadlines, idle expiry, credits, consents, transitions | **code** | `policies`, `session_service`, `lifecycle` |

## Checkpoints and recovery

* **Business rows are the source of truth** (session, turns, evaluations, report). Nodes save them in
  deterministic steps; nothing depends on the model "remembering" to save.
* **Graph checkpoints** (`platform_core/graph_runtime/checkpointing.py`, Django tables, thread id = session id)
  only remember where a run stopped - normally at `wait_for_answer`. The checkpoint id is stored on the waiting turn
  (`Turn.resume_checkpoint_id`); an answer resumes from exactly that checkpoint.
* They do not commit atomically with the rows. Writes are buffered during a run and flushed by the request thread
  when it ends. If the checkpoint is missing or older than the rows (crash between the two, manual cleanup),
  `graph_factory.recover()` rebuilds the waiting point from the rows (`update_state(as_node=...)`) and the answer
  proceeds. Tested by deleting all checkpoints mid-interview.
* A model failure mid-run leaves the answer saved and the session `evaluating`; re-sending the same answer
  (same idempotency key) resumes from the same checkpoint.

## Concurrency, idempotency, stale results

| Operation | Guarantee |
| --- | --- |
| create | `Idempotency-Key` required; (user, key) unique; the credit hold uses the same key → one session, one charge |
| submit_answer | session row locked; only the current turn may be answered (else 409 `stale_turn`); same key → same result; late (deadline + 3 s) → `timed_out` |
| cancel_turn | only the newest, unanswered turn, while awaiting an answer; reopens the previous turn; the withdrawn question keeps its number and is never asked again |
| start / resume / cancel | idempotent (starting a started session returns it) |
| interview.completed | outbox key `interview.completed:<id>` → at most one event; handlers idempotent |
| credits | held at create; committed when the session completes or is cancelled after ≥ 1 answer; released when cancelled/expired/failed before any answer |

## Failure handling

| Failure | Behaviour |
| --- | --- |
| Model unavailable while answering | 503; answer kept; resend the same key to retry |
| Model unavailable at start | session → failed, credit released |
| Report generation fails | session → failed, `Report.status=failed`; operator retry (`report_service.retry`, runbook) |
| Candidate idle / never starts / deadline passes | sweeper (every minute): complete with a report if there are answers, else expire and release |
| Voice/video drop (closed tab, lost network) | the session just goes idle; reopening the page asks the current question again; otherwise the sweeper completes or expires it |
| Lost checkpoint | rebuilt from rows (above) |
| Outbox handler error | retried up to 5 times, then `failed` for operators |
| MCQ bank empty for a topic | generated items validated (4 distinct options, one answer, explanation) and stored unreviewed |
