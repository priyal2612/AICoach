# 2. AI Coach

## Module layout (`backend/ai_coach`)

| Folder | Responsibility |
| --- | --- |
| `api/` | routes and request schemas: the chat, and each capability's standalone endpoint |
| `application/` | use cases: `conversation_service` (send, confirm a launch), `interview_launcher` (propose, confirm), `context` (minimal per-step context) |
| `domain/` | `entities` (CapabilityResult, Card, ChatReply), `policies` (context needs, dependencies, limits, launch fields) |
| `orchestration/` | the LangGraph graph: `state`, `router` (+ plan validation), `nodes`, `graph`, `output_assembler`, router prompt |
| `capabilities/<name>/` | one folder per specialist: `service.py` (or `agent.py`), `schemas.py`, `validators.py`, `prompts/<name>_v1.txt` |
| `integrations/` | `interview_client.py`: in-process (→ `ai_interview.public`) or HTTP adapter |
| root | `models.py`, `repositories` (queries live in services; no separate repo layer needed yet), `prompts.py` (registration), `handlers.py` (events), `erasers.py`, `exporters.py`, `public.py` |

The same capability services back the chat graph and the standalone pages (`/coach/roadmaps`, `/coach/qna`,
`/coach/resume`).

## The graph (one run per candidate message)

```mermaid
flowchart TD
  S([START]) --> R[route\nLLM: RoutePlan] --> V{validated plan}
  V -->|clarify| E([END: the question is the reply])
  V -->|parallel| P[run_parallel_step × N\nSend fan-out] --> E2([END])
  V -->|single / sequential| N{next step}
  N -->|capability| RS[run_step] --> N
  N -->|interview_launch| PL[propose_launch\npreview: valid? credits? consents?]
  PL -->|needs confirmation| AC[await_confirmation\ninterrupt ⏸] --> L[launch\ncreate session via interview_client] --> N
  PL -->|cannot run| N
  N -->|done| E3([END])
```

The reply is assembled deterministically from the results (`output_assembler.py`), also at the ⏸ pause, which is
a real LangGraph `interrupt()`: the run is checkpointed and resumed by `POST conversations/<id>/launches/<id>`.

### When one, several, parallel, or clarify

The router model proposes `{mode, steps, clarification}`; `router.validate()` decides:

| Situation | Mode | Rule (code) |
| --- | --- | --- |
| One need | single | one step |
| Steps where one reads another's output (`resume_checker` → `resume_builder`, `resume_checker` → `interview_launch`) | sequential | `DEPENDS_ON` sorts them; parallel is downgraded |
| Independent steps (a roadmap and interview questions) | parallel | only if no dependency, no `interview_launch`, ≤ `AI_COACH_MAX_PARALLEL` |
| Essential detail missing that the profile can't supply | clarify | the clarification text is the reply; nothing runs |
| Unknown capability, duplicates, > 3 steps | - | dropped / capped |

### Node, tool and capability inventory

| Name | Kind | Input | Output | Permissions / tools | Data it writes |
| --- | --- | --- | --- | --- | --- |
| `route` | **agent decision** (one structured call) | message, profile, last turns | `RoutePlan` | none | - |
| `guidance` | **agent** (tool loop, ≤ 3 rounds) | instruction, message, profile, turns, prior results | text | read-only: `get_profile`, `search_jobs`, `get_job`, `my_roadmaps`, `my_interview_results`, `find_resources` | - |
| `roadmap` | service + bounded call | goal, type, level, hours/week, target date | `RoadmapOut` → validated | none (catalog lookup is code) | `Roadmap`, `RoadmapStep` |
| `interview_qna` | service + bounded call | role, focus, topics, count / question + answer | `QuestionsOut` / `AnswerFeedbackOut` | none | - |
| `resume_checker` | service + bounded call | resume (saved or pasted), target, JD / job id | `CheckOut` → validated | none | `ResumeCheck` |
| `resume_builder` | service + bounded call | facts (build) or resume + instructions (improve), prior issues | `ResumeDraftOut` → validated | none | `ResumeDraft` |
| `propose_launch` | deterministic | router args ∩ `LAUNCH_FIELDS`, profile | confirmation card | `interview_client.preview` | `InterviewLaunch` (proposed) |
| `await_confirmation` | deterministic (interrupt) | - | the candidate's decision | - | checkpoint |
| `launch` | deterministic | decision + consents | launched card | `interview_client.create` (idempotent per launch) | `InterviewLaunch` (launched) |
| `assemble` | deterministic | results | reply text + cards | - | `Message` |

### Deterministic guarantees (whatever the model says)

* **Context minimisation** (`domain/policies.CONTEXT`): the resume goes only to the resume capabilities; the
  conversation only to the router and guidance; prior results only to capabilities that depend on them; AI
  Interview receives a validated configuration and stable ids, never the conversation.
* **Roadmaps**: weeks are scheduled from hours; feasibility against the target date is computed; links come only
  from the verified catalog.
* **Resumes**: the builder/improver output passes `validators.enforce`: numbers and years absent from the
  candidate's material become `[add number]`, unsupported skills/links are reported. Checker suggestions that add
  claims are flagged. The checker score is anchored 30 % to rule-based checks.
* **Interview launch**: nothing is created or charged before the candidate confirms the configuration, the credit
  cost and each required consent on the card; a new message closes an open proposal; re-confirming returns 409.
* **Credits**: `coach` per message; each capability draws its own feature (`roadmap`, `qna`, `resume_check`,
  `resume_build`); interview credits are AI Interview's.

## Coach → Interview hand-off

1. Router: `interview_launch` (after `resume_checker` if both were asked).
2. `propose_launch` → `interview_client.preview(config)` → `InterviewPreview{available, credits, required_consents}`.
3. Card in the reply; the run pauses (checkpoint).
4. Candidate confirms (with consents) → `launch` → `interview_client.create(config, consents, idempotency_key="coach-launch-<launch id>", source_ref="coach_conversation:<id>")`.
5. The candidate opens `/interview/sessions/<id>` (the standalone Interview UI) and starts it there.
6. On completion AI Interview publishes `interview.completed`; `ai_coach/handlers.py` fetches the authorised
   `ReportSummary`, stores `InterviewSummary` and posts it into the originating conversation.

The in-process client calls `ai_interview.public`; with `AI_COACH_INTERVIEW_CLIENT=http` the same calls go over
the Interview API (preview, create, summary) with timeouts - for a separate deployment.
