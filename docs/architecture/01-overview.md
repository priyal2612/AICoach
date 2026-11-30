# 1. Overview: boundaries, processes, dependencies

AI Coach and AI Interview are two modules of one modular monolith (one repository, one backend deployment to
start), shaped like knxt-platform apps so they can move into it unchanged (see 05-operations.md, "Moving into
knxt-platform"). Real-time media and (later) candidate code execution run outside the API process.

## Product boundaries

| | AI Coach (`backend/ai_coach`) | AI Interview (`backend/ai_interview`) |
| --- | --- | --- |
| Purpose | Conversational career help | Formal, timed or evaluated interview sessions |
| Capabilities | guidance, roadmaps, interview Q&A *preparation*, resume checker, resume builder | MCQ, conversational (typed, voice, video), coding (designed, not built), proctoring |
| Owns | conversations, roadmaps, resume checks/drafts, launch proposals, interview summaries it was given | sessions, turns, evaluations, transcripts, reports, consents, recordings, proctoring data, MCQ bank |
| Entry | `/api/v1/coach/`, `apps/web` /coach | `/api/v1/interview/`, `apps/web` /interview - usable without the Coach |
| Talks to the other | only `integrations/interview_client.py` → `ai_interview.public` | never imports the Coach; publishes `interview.completed` |

Interview Q&A *preparation* (practice questions, sample answers, answer coaching) is a Coach capability; a timed or
scored session is AI Interview. Practice vs assessment is a separate dimension inside AI Interview: it decides what
the candidate sees during the session (feedback, explanations), not which engine runs.

## End-to-end architecture

```mermaid
flowchart LR
  subgraph Browser["apps/web (Next.js)"]
    C["features/ai-coach"]
    I["features/ai-interview"]
  end
  subgraph API["API process (Django + DRF)"]
    CO["ai_coach\nLangGraph coach graph"]
    IN["ai_interview\nLangGraph interview graphs"]
    PC["platform_core\nllm · graph_runtime · messaging · storage · security · observability · host"]
    SA["standalone\n(knxt stand-ins: users, profiles, jobs, credits, AI gateway)"]
  end
  subgraph Workers["Workers"]
    BW["background worker\nreports · recordings · retention · sweeper"]
    EC["event consumer\noutbox delivery"]
  end
  subgraph Infra["Infrastructure"]
    DB[("Database\nbusiness rows + graph checkpoints + outbox")]
    OS[("Object storage\nresumes · recordings · reports")]
    LLM["LLM providers\n(via gateway)"]
    SV["Sarvam"]
  end
  C -->|/api/v1/coach| CO
  I -->|/api/v1/interview| IN
  I -->|spoken answers (WAV), recording pieces| IN
  CO -->|interview_client → public.py| IN
  CO & IN --> PC --> SA
  PC --> DB
  PC --> LLM
  IN --> OS
  BW --> DB
  EC -->|interview.completed| CO
  IN -->|STT / TTS| SV
```

## What runs where

| Process | Runs | Why separate |
| --- | --- | --- |
| API (Django/WSGI) | REST for both modules, graph runs per request (one turn of a graph per request) | short requests (< 30 s), stateless |
| Background worker (Celery, `ai` queue) | report generation, the session sweeper (expiry, deadlines), retention deletes | slow or scheduled work off the request path |
| Event consumer | delivers outbox events (and retries failed handlers) | at-least-once delivery after commit |
| Coding sandbox (later) | runs candidate code in isolated containers | untrusted code never runs in API or agent processes |

## Dependency direction

```
apps/web ──HTTP──▶ ai_coach ──▶ ai_interview.public (only) ──▶ ai_interview internals
                      │                                              │
                      └──────────────▶ platform_core ◀──────────────┘
                                          │
                                          └──▶ standalone (here) / knxt apps' public.py (in knxt)
```

Enforced by import-linter (`backend/pyproject.toml`): the Coach imports only `ai_interview.public`; AI Interview
never imports the Coach; `platform_core` imports neither app. Each module owns its tables and checks authorisation
at its boundary (another candidate's id is 404).

## Lean MVP vs deferred

Built here: everything in the four documents that follow, except:

| Deferred | Status | Interface already in place |
| --- | --- | --- |
| Coding rounds | policy refuses `coding` (501) | `modes/coding/{schemas,sandbox_client}.py`, `execution/coding_sandbox/README.md` |
| Interviewer avatar (static or talking head) | not offered; the interviewer is voice-only, video means the candidate's camera | `interviewer_visual` dimension kept (only `none` valid) |
| Live human interviewer | not built | needs real-time video, i.e. a media server (e.g. LiveKit) added then |
| Admin app (`apps/admin`) | review queue lives in apps/web for staff | `/api/v1/interview/review/flags` |

No folder exists only to mirror the spec: a folder is created when it holds code.
