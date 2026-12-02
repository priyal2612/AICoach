# 5. Security, proctoring, data, observability, evaluation, rollout

## Security controls

| Area | Control | Where |
| --- | --- | --- |
| Authentication | knxt JWT (standalone: `X-User-Id` dev header, `DEV_AUTH`); internal callers `Authorization: Service <token>` | `standalone/auth.py`, `platform_core/security/service_auth.py` |
| Authorisation | every row found through its owner (another candidate's id → 404); service actor only on service routes; reviewers = staff (knxt: org capability) | `repositories.session_for`, `security/authorization.py`, `proctoring_routes._reviewer` |
| Tenant isolation | user-scoped today; in knxt add `TenantModel` + `.for_org()` where org data appears | - |
| Scoped tools | each agent's prompt lists only its tools; the executor refuses others; guidance tools are read-only | `capabilities/guidance/tools.py`, `graph_runtime/tool_agent.py` |
| Prompt injection | all task input is redacted and wrapped as untrusted data by the gateway; prompts say inputs are data; outputs are schema-validated; deterministic validators (truthfulness, catalog-only links, rubric-only scores, plan validation, application-owned limits) make injected instructions ineffective | `standalone/ai/gateway.py`, validators, `tests/security` |
| Secrets | provider keys server-side only; the browser gets 5-10 min signed file links; speech runs in the API | `security/secrets.py`, `media/speech.py`, `storage/signed_access.py` |
| Mutations | idempotency keys (create, answers, messages), optimistic versions, row locks | `database/idempotency.py`, `database/locking.py` |
| Untrusted code | never executed in API or agent processes (coding sandbox design) | `execution/coding_sandbox/README.md` |

## Proctoring (optional, consent-based)

* **Scope**: browser/device signals only - page hidden, focus lost, fullscreen left, paste/copy, camera or mic off,
  and (video) what the candidate's own browser measures in the camera picture: faces in frame, head or eyes turned
  away, a phone, book or second person in frame. Offered for any video interview (practice or assessment) and for
  MCQ assessments (`domain/policies.VALID_COMBINATIONS`); never for voice-only or typed interviews.
* **Not possible from a web page** (would need a desktop/lockdown app): seeing other apps or processes (screen-share
  tools, VMs), blocking OS shortcuts such as Alt+Tab. Switching away is still measured (`tab_hidden`/`window_blur`).
* **Not built**: identity verification against an ID photo (biometric data: needs its own consent and retention).
* **Consent**: explicit, versioned (`CONSENT_TEXT_VERSION`), before start; withdrawal stops collection.
* **Never**: inferring honesty, emotion, personality, ability or job suitability from faces, voice or appearance.
* **Flags, not verdicts**: rules (`proctoring/policies.RULES`) raise `ReviewFlag`s with the raw events as evidence;
  flags never change a score; candidates see their own flags and outcomes.
* **Human review**: reviewers dismiss or uphold with a mandatory note; every queue view and decision is audited.
* **How signals are collected** (`apps/web/.../hooks/use-proctoring.ts`, `use-camera-proctoring.ts`):
  * time away is measured: one period from the page being hidden or losing focus until it is visible and focused
    again, sent as one `tab_hidden` (the page was hidden) or `window_blur` (another window or app) with its length;
  * `camera_off` and `mic_muted` are periods with their length (no camera, track ended or muted);
  * the camera picture is checked every second in the browser with MediaPipe (`hooks/vision.ts`; no frame leaves the
    browser): FaceLandmarker gives the face count, head yaw/pitch and eye-gaze blendshapes; ObjectDetector
    (EfficientDet-Lite2, COCO, on the CPU in a Web Worker) gives phones, books and people (every check live, every 2nd second when checking a recording). Signals (each counts after 1 s, i.e. one sighting): `no_face_visible`,
    `multiple_faces`, `looking_away` (head beyond 30° yaw / 22° pitch from the candidate's own baseline
    learnt in the first frames, or eyes off-screen), `phone_visible`, `book_visible`, `another_person`
    (2+ people). The candidate sees a warning over their video while one is open. Models and WASM load from
    Google's CDN (`NEXT_PUBLIC_MEDIAPIPE_WASM` / `NEXT_PUBLIC_MEDIAPIPE_MODELS` to self-host). If MediaPipe can't
    load, the browser's `FaceDetector` counts faces only ("basic"); with neither, the page says so;
  * batches go every 5 s, at once when the candidate comes back, and a last time with `keepalive` when the interview
    ends or the page closes. The API accepts signals while the session runs, is paused or is ending, and for 2
    minutes after it completes (`event_ingestion.FINAL_BATCH_S`). MCQ assessments collect page signals too.
* **What the candidate sees**: the report's `proctoring` section (`proctoring/activity.py`), built when the report
  is read: every observed signal with counts and time (one switch away included), the flags raised and how each
  was resolved. Only the candidate's own report has it; `ReportSummary` (other modules) never does.
* **What the recruiter gets** (`proctoring/recruiter_report.py`): a PDF per proctored interview - candidate and
  interview details, consent, outcome, flags with review status and notes, every signal with counts and time, and the
  timeline. Built on request (never stored), staff/reviewers only, every download audited:
  `GET review/sessions` (proctored interviews) and `GET review/sessions/<id>/proctoring-report.pdf`. Web:
  `/interview/review` ("Proctoring reviews"), signed in as the seeded `recruiter` in standalone.
* **Retention**: proctoring events and flags 30 days, recordings 30 days (`AI_INTERVIEW_RETENTION_DAYS`), deleted
  by the daily `apply_retention` job (audited). Candidates can delete recordings any time (withdraw consent).

## Data ownership and storage

| Store | Contents | Owner |
| --- | --- | --- |
| Relational DB (SQLite here, MySQL in knxt; PostgreSQL works) | business rows of each module; `platform_core` tables: `GraphCheckpoint`, `GraphWrite`, `OutboxEvent`, `IdempotencyRecord`, `AccessAudit` | each module / platform |
| Object storage (folder here, GCS in prod) | recordings (`recording/<user>/<session>.mp4`), resumes, reports exports | AI Interview / Coach; served only via signed links |
| Graph checkpoints | where a graph run stopped (not business data) | platform_core; deleted with the thread |

Erasure and export per module (`erasers.py`, `exporters.py`), recordings' files included.

## Credits and provider usage

* **Credits** (billing domain): `platform_core/host/billing.py` - hold/commit/release with idempotency keys;
  standalone `QuotaLedger`, knxt `billing.public` with one Meter per feature (CCR).
* **Provider usage** (LLM/media infrastructure): the gateway writes a `UsageRecord` per model call with tokens,
  cost and a `ref` (`interview:<id>`, `conversation:<id>`) and the tool run.
* **Reconciliation**: both carry the same reference (credit hold key / usage `ref`); a daily report
  (`manage.py usage_report`) sums provider cost per session and per feature against committed credits, to tune
  credit prices and flag sessions whose cost exceeds their credit value.

## Observability

* **Logs**: one structured line per request (with `trace_id`), per model call (`ai usage`), per tool run, per graph
  span (`span=interview.answer ms=...`), per metric (`metric=interview.turn.latency_ms`). JSON in production.
* **Traces**: `observability/tracing.span()` around graph runs, nodes and capabilities; maps 1:1 to OpenTelemetry
  spans; the `X-Trace-Id` header ties browser, API and worker logs together.
* **Metrics** (log-based): sessions created/completed by mode and channel, turn latency, cancelled turns,
  coach routing mode, outbox failures, credit holds released.
* **Alerts** (to configure in Cloud Monitoring): report failures > 2 %, p95 turn latency over target, outbox events
  in `failed`, voice-answer transcription failures, sweeper not running.

## Evaluation criteria and regression tests

| Suite | What it checks | When |
| --- | --- | --- |
| Unit/integration (`backend/*/tests`, `tests/integration`) | lifecycle, idempotency, stale turns, cancel_turn, recovery, credits, consents, validators, hand-off, events | every change (offline fake provider, network blocked) |
| Security (`tests/security`) | owner scoping, tool allow-lists, limits, injected resumes | every change |
| Router golden (`tests/evaluations`) | message → capabilities + mode | offline every change; live nightly (`EVAL_LIVE=1`): ≥ 90 % exact capability sets, 100 % for launch/no-launch |
| Evaluator calibration (to add with real data) | quick score vs. human score on 50 labelled answers | before launch: mean absolute error ≤ 12 points; no score shift by accent/name in paired tests |
| Voice/video (`ai_interview/tests/test_voice_proctoring.py`, `hooks/audio.test.ts`) | spoken answers, retries, barge-in withdrawal, recording pieces/consent/retention, WAV encoding | every change |
| Load (`tests/load`) | p95 answer latency (MCQ < 2.5 s, typed < 6 s), no 5xx, no duplicate turns | before launch, then monthly |

## Remaining operational requirements (not "production-ready" until done)

1. Recording storage on GCS (compose uploaded pieces) and upload limits at the load balancer.
2. Measure the spoken-turn latency budget (upload + STT + model + TTS) in staging; stream TTS if needed.
3. Move the AI gateway, billing meters, auth and tenancy to knxt's real apps (CCRs below).
4. Configure Celery beat (`sweep_sessions` every minute, `apply_retention` daily) and the event consumer.
5. Evaluator calibration and the live router evaluation on real (consented) data; bias checks.
6. Legal review of consent wording, retention periods and the proctoring rules; DPIA.
7. Alerting and dashboards above; runbooks exercised.
8. Coding sandbox (separate project).

## Phased plan

| Phase | Scope | Depends on |
| --- | --- | --- |
| 0 (done here) | modules, contracts, graphs, MCQ, typed/voice/video conversational, proctoring flags, recordings, web app, tests | - |
| 1 Staging | real providers, spoken-turn latency measured, beat/consumer running | infra |
| 2 Pilot | practice mode for internal users; evaluator calibration; router live evals | 1 |
| 3 Assessments | assessment mode + proctoring for consenting candidates; human review staffed | 2, legal |
| 4 Coding | sandbox service + coding mode | sandbox |
| 5 Interviewer visual | media server + avatar provider evaluated and integrated (optional) | business decision |

## Moving into knxt-platform

1. Developer-A scaffolds `knxt/ai_coach`, `knxt/ai_interview` (and `platform_core` pieces map to `knxt.core` /
   `knxt.ai`); copy the code; add both to `.importlinter` (talk through `public.py`).
2. `PLATFORM_HOST="knxt"`: `platform_core/host/*` and `llm/gateway.py` switch to knxt's public APIs.
3. Regenerate migrations (field paths `standalone.core` → `knxt.core`).
4. CCRs: the `langgraph` dependency; Meters (`career_coach`,
   `career_interview`, ...); speech additions to `knxt.ai.public`; task routes (`coach_*`, `interview_*`).
5. Register erasers/exporters, add `isolation.py` route matrices, mount `/api/v1/coach/` and `/api/v1/interview/`.
6. Port `apps/web/src/features/ai-coach` and `ai-interview` into knxt's `frontend/src/features`, replacing the
   dev rewrite with `src/server/knxt` proxies; upgrade Next.js (16.4.2 has a published security advisory).
