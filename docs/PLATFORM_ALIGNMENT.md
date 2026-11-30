# AI Coach: aligned with knxt-platform

The coach is a standalone feature today and becomes an app inside knxt-platform later. This document records what was
changed so that the move is a copy plus a settings switch, not a rewrite.

## The rule

The coach reaches its host **only** through `coach/platform/`. Every function there has the same name, signature,
types and errors as the knxt-platform public contract it stands for:

| `coach.platform.*` | In KonnectNXT it is | Standalone it is |
| --- | --- | --- |
| `ai.generate(actor, task, input, output_model)`, `ai.register_prompt(...)`, `ai.stream_chat`, `ai.speech_to_text`, `ai.text_to_speech`, the `AI*` errors | `knxt.ai.public`, `knxt.ai.errors` (LiteLLM gateway, routes.toml, budgets, UsageRecord) | `standalone.ai` - a compact copy of the same gateway on LiteLLM |
| `ActorRef`, `Transcript` | `knxt.contracts.actor`, `knxt.contracts.voice` | `standalone.contracts` |
| `core.BaseModel`, `core.UUIDv7Field`, `core.errors` (`KnxtError`, `NotFound`, `Conflict`, `ValidationFailed`, `EntitlementExceeded`), problem+json | `knxt.core` | `standalone.core` (copies) |
| `profiles.get_snapshot(actor)`, `profiles.get_resume_text(actor)` | `knxt.profiles.public` (`own_profile_id`, `profile_documents`) | the stand-in `Profile` model |
| `jobs.search / get / recent` | `knxt.jobs.public` (`list_open_jobs`, `get_job_card`) | the stand-in `Job` model |
| `billing.reserve(actor, feature)`, `billing.remaining(actor)` | `knxt.billing.public` (`reserve` / `commit` / `release`, one Meter per coach feature) | the stand-in `QuotaLedger` |

`settings.COACH_PLATFORM` picks the host: `standalone` (default here) or `knxt`.

## Technology, matched to knxt-platform

| Area | Before | Now (same as knxt-platform) |
| --- | --- | --- |
| Python / packaging | 3.10, `requirements.txt` | 3.13, `uv` + `pyproject.toml` (`uv sync`, `uv run ...`) |
| LLM access | hand-written Gemini REST client, own tool-calling loop over provider function calls | **LiteLLM** behind a gateway with the `knxt.ai.public` signatures; default `openai/gpt-6-luna` (`LLM_DEFAULT_MODEL`), Gemini/Claude by config |
| Prompts | one `FEATURES` dict, system prompt per call | each task registered with `register_prompt(task, version, template, output_model)` in `coach/prompts.py` |
| Model per task | `COACH_MODEL_MAIN` / `COACH_MODEL_LIGHT` | `routes.toml` (effort, max_output_tokens, model per task) |
| Structured output | "reply with JSON", parse, one retry | strict JSON schema (`response_format`), validation, one repair retry, refusal and cut-off checks |
| Untrusted input | per-field `<untrusted_data>` tags | the whole task input redacted (emails, phones) and wrapped in a hashed data block |
| Tool calling | provider-native function calling | `AgentStep {reply, tool_calls}` structured output over `generate` - works on every provider and needs no platform contract change |
| Speech | Sarvam, Gemini fallback | `speech_to_text` / `text_to_speech` with the knxt signatures (Sarvam; fake offline) |
| Identity | int user ids, `user` passed everywhere | UUIDv7 users, `ActorRef` first argument of every service |
| Keys | int auto ids, soft delete | UUIDv7 (`BaseModel`), hard delete + erasers/exporters for personal data |
| Errors | `{"error": code}` | problem+json with a stable `code` (`KnxtError`) |
| Background work | thread pool | Celery tasks (`ai` queue); `COACH_ASYNC=thread` / `inline` locally |
| Tests | `manage.py test`, socket monkeypatch | `pytest` + `pytest-django` + `pytest-socket` (network blocked) |
| Lint / types | none | `ruff`, `mypy` (knxt's configuration) |
| Usage records | `AiUsage` per call | written by the gateway (`UsageRecord`), as in knxt |

## Layout

```
backend/
  pyproject.toml            uv project, Python 3.13, knxt pins, ruff/mypy/pytest config
  config/settings/          base.py, local.py, test.py (as knxt: config.settings.test)
  coach/                    THE APP - moves to knxt/coach unchanged except migrations
    platform/               the only seam to the host (see the table above)
    prompts.py              register_prompt() for every coach task
    agents.py               the AgentStep loop, the supervisor and the specialists
    ai_fake.py              offline provider (knxt Provider protocol: complete(ChatRequest) -> ChatResult)
    services/               roadmap, practice, interview, fit, resume, catalog, memory, chat
    erasers.py / exporters.py
    tasks.py                Celery tasks (summary, resume review)
  standalone/               what KonnectNXT already provides - deleted on the move
    core/  ai/  contracts.py  models.py (User, Profile, Job, QuotaLedger, UsageRecord)  auth.py  api.py
```

## Moving into knxt-platform (checklist)

1. Copy `backend/coach/` to `knxt-platform/backend/knxt/coach/` (Developer-A scaffolds the app; lane per the ticket).
2. Set `COACH_PLATFORM = "knxt"` (or replace each `coach/platform/*.py` body with its knxt import).
3. Delete `coach/migrations/` and run `makemigrations coach` (field paths change from `standalone.core` to `knxt.core`).
4. Add the coach tasks to `knxt/ai/routes.toml` (copy the `[tasks.coach_*]` blocks from `standalone/ai/routes.toml`).
5. CCR: billing meters for the coach features (`coach_chat`, `coach_roadmap`, ...), mapped in `COACH_METERS`.
6. Register `coach/erasers.py` and `coach/exporters.py` with `knxt.core.erasure` (`@eraser("coach", ...)`, `@exporter("coach")`).
7. Mount `knxt.coach.api.urls` at `/api/v1/coach/`; add `knxt/coach/tests/isolation.py` (owner, other user, guest, anonymous).
8. The standalone stand-in endpoints (`profile`, `profile/resume`, `jobs`, `quota`) are not moved: the frontend uses the
   profiles, jobs and billing apps.
9. In tests, install the coach fake with `knxt.ai.providers.set_provider(CoachFakeProvider())`.

## Behaviour that changed

* Speech: the Gemini transcription fallback is gone (knxt speech is Sarvam or its self-hosted service). Without
  `SARVAM_API_KEY`, `POST speech/transcribe` returns 503 `ai_unavailable`; text-to-speech still returns 204 and the
  UI uses the browser's voice. Sarvam's read timeout is knxt's 20 s, tuned for live calls: very long spoken answers
  may time out.
* Coach services refuse guests and system actors (`coach.platform.actor.user_id` raises 403 `permission_denied`).
* AI failures are 503 `ai_unavailable` (was 502), 422 `ai_refused` or 502 `ai_output_invalid`; error bodies are
  problem+json (`code`, `detail`) instead of `{"error", "detail"}`.
* Ids are UUIDs (text) everywhere, including tool arguments; the dev header takes a username or a UUID.
* The local database is a new file (`~/.aicoach/coach.sqlite3`); the old `db.sqlite3` is left untouched. Re-run
  `migrate` and the seed commands.
* Models: the scorecard's `dimensions` is a fixed object (strict JSON schema can't express free-form dicts).

## Not done yet

* drf-spectacular annotations on the coach views (the dependency and settings are in place).
* Token-by-token streaming of chat replies (`stream_chat` exists in the seam; the SSE endpoint still streams the
  finished reply).
* Budgets per user per day (knxt's `KNXT_AI_DAILY_BUDGETS_USD`) are not enforced by the standalone gateway.
