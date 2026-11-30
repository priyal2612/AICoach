# Operations runbook

## A report failed (session `failed`, `Report.status=failed`)

1. Check the log line `report failed` (session id) and the model call's `ai usage` line for the error code.
2. Retry once the provider is healthy:
   `uv run python manage.py shell -c "from ai_interview.application import report_service; report_service.retry('<session id>')"`
3. The retry publishes `interview.completed` if it succeeds (once - the outbox dedupes).

## Sessions stuck in `awaiting_answer` / `evaluating`

The sweeper (`ai_interview.tasks.sweep_sessions`, every minute via Celery beat) completes or expires them. If beat
is down, run it by hand: `... -c "from ai_interview.application import session_service; print(session_service.expire_stale())"`.
A session stuck in `evaluating` after a model failure resumes when the client re-sends the same answer key.

## Outbox events in `failed`

`OutboxEvent.objects.filter(status="failed")` - read `last_error`, fix the handler, set them back to `pending`;
the event consumer (`python -m workers.event_consumer`) delivers them. Handlers are idempotent.

## Lost or corrupt graph checkpoints

Safe to delete `GraphCheckpoint` / `GraphWrite` rows for a session: the next answer rebuilds the waiting point
from the session's rows (`graph_factory.recover`). Never edit business rows to "fix" a checkpoint.

## Recording missing

Recordings are made in the candidate's browser. A recording stays `recording` only while the interview runs;
when it ends, the pieces that arrived become the recording (`ready`), or `failed` if none did (camera blocked,
upload failures: look for `recordings/chunks` 4xx in the API logs). Files past `expires_at` are deleted by `apply_retention` (daily) - expected.

## Deleting a person's data

`ai_coach.erasers.erase(user_id)` and `ai_interview.erasers.erase(user_id)` (recording files included); exports
via the `exporters`. In knxt these are registered with `knxt.core.erasure`.
