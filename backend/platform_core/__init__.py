"""Shared infrastructure for AI Coach and AI Interview: no business rules live here.

    llm/            the AI gateway seam (knxt.ai.public), prompt loading, the offline fake provider
    graph_runtime/  LangGraph: a database checkpoint saver, run configuration, the tool-calling agent loop
    messaging/      the transactional outbox: publish / subscribe / dispatch (knxt.core.events)
    database/       idempotency for mutations, optimistic version locks
    storage/        object storage and signed, expiring access URLs (knxt.core.storage)
    security/       ActorRef, owner checks, access audit, secrets
    observability/  tracing spans and metrics as structured log lines
    host/           adapters to what knxt's other apps own: profiles, resumes, jobs, billing (credits)

`settings.PLATFORM_HOST` picks the host: "standalone" (the stand-ins in standalone/) or "knxt" (knxt-platform).
"""

from __future__ import annotations

from django.conf import settings


def on_knxt() -> bool:
    return getattr(settings, "PLATFORM_HOST", "standalone") == "knxt"
