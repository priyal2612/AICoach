# KonnectNXT Career AI: AI Coach and AI Interview

Two separate capabilities in one modular monolith, built to move into knxt-platform unchanged:

* **AI Coach** - career guidance, learning roadmaps, interview Q&A preparation, resume checker, resume builder.
  A LangGraph router decides which capabilities run (one, in sequence, in parallel, or a clarifying question).
* **AI Interview** - MCQ assessments and conversational mock interviews (typed, voice, or video with the
  candidate's camera), practice or assessment, optional consent-based proctoring, reports. Usable on its own;
  the Coach starts one only when the candidate asks and confirms.

Coding rounds and an interviewer avatar are designed but not built (the interviewer is voice-only).

## Layout

```
apps/web/                         Next.js app: src/features/ai-coach, src/features/ai-interview, src/shared
backend/                          Django project
  ai_coach/                       api · application · domain · orchestration (LangGraph) · capabilities/* · integrations
  ai_interview/                   public.py · api · application · domain · orchestration · modes/{conversational,mcq,coding}
                                  · evaluation · media (speech) · proctoring · tools
  platform_core/                  shared infrastructure, no business rules: llm · graph_runtime · messaging · database
                                  · storage · security · observability · host (adapters to knxt's profiles/jobs/billing)
  standalone/                     stand-ins for what knxt already provides (users, profiles, jobs, credits, AI gateway)
  workers/                        background worker (Celery) and the outbox event consumer
execution/coding_sandbox/         design only
contracts/                        OpenAPI routes, JSON Schemas of the API bodies and events
infrastructure/docker/            optional Redis (Celery broker)
tests/                            integration · security · evaluations · load (unit tests live in each app)
docs/                             architecture (start at 01-overview.md) · api · agent_design · runbooks
```

Module rules (import-linter): the Coach imports only `ai_interview.public`; AI Interview never imports the Coach;
`platform_core` imports neither.

## Run

See [docs/runbooks/local-development.md](docs/runbooks/local-development.md). In short:

```bash
cd backend && uv sync && uv run python manage.py migrate && uv run python manage.py seed_demo
uv run python manage.py runserver 127.0.0.1:8000
cd apps/web && pnpm install && pnpm dev          # http://127.0.0.1:3100
```

Without an LLM key a deterministic offline provider answers every task. Voice and video need only a Sarvam key:
the browser sends spoken answers to the API and plays the questions it voices (no media server).

## Documentation

1. [Overview: boundaries, processes, dependencies, MVP](docs/architecture/01-overview.md)
2. [AI Coach: graph, node/tool inventory, hand-off](docs/architecture/02-coach.md)
3. [AI Interview: lifecycle, modes, checkpoints, concurrency, failures](docs/architecture/03-interview.md)
4. [Voice and video: browser to API, Sarvam, barge-in, recordings](docs/architecture/04-voice-video.md)
5. [Security, proctoring, data, observability, evaluation, rollout, moving into knxt](docs/architecture/05-operations.md)
6. [AI Interview as a stand-alone service (design, not built yet)](docs/architecture/06-interview-service.md) and its
   [API contract](docs/interview-service/openapi.yaml)
6. [API and event contracts with examples](docs/api/contracts.md)
7. [End-to-end examples per mode and the Coach hand-off](docs/agent_design/end-to-end-examples.md)
8. [Operations runbook](docs/runbooks/operations.md)
