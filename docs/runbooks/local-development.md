# Local development

Needs uv (Python 3.13) and Node 20+ with pnpm. Docker is optional (Redis for Celery).

```bash
# API
cd backend
uv sync
uv run python manage.py migrate
uv run python manage.py seed_demo            # users asha (free) and ravi (pro), jobs, the catalog, the MCQ bank
uv run python manage.py runserver 127.0.0.1:8000

# Web app (http://127.0.0.1:3100; /api/v1 is forwarded to the API)
cd apps/web
pnpm install
pnpm dev
```

Without an LLM key a deterministic offline provider answers every task, so everything except real speech runs
offline. Set `OPENAI_API_KEY` or `GEMINI_API_KEY` in `.env` for real models; `SARVAM_API_KEY` for speech.

Voice and video interviews need only the API, the web app and `SARVAM_API_KEY`: the browser sends each spoken
answer to the API and plays the question audio it returns. Open the web app on `localhost` or `127.0.0.1`
(browsers allow the microphone and camera only there or on HTTPS) and allow them when asked. Headphones stop the
interviewer's voice from being picked up as an answer.

Background work runs in a thread pool locally (`BACKGROUND_MODE=thread`); with Redis set
`CELERY_BROKER_URL` and `BACKGROUND_MODE=celery` and run `celery -A config worker -Q ai -B`.

## Checks

```bash
cd backend
uv run pytest                                   # backend + tests/ (integration, security, evaluations)
uv run ruff check . ../tests && uv run mypy ai_coach ai_interview platform_core standalone workers config
uv run lint-imports                             # module boundaries
uv run python manage.py makemigrations --check --dry-run --settings=config.settings.test
uv run python manage.py export_contracts        # contracts/ (diff it)
cd ../apps/web && pnpm typecheck && pnpm test && pnpm build
```
