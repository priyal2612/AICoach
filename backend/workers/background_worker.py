"""Background jobs. Arguments are ids only; each job re-reads state, so a retry or a late run is safe.

settings.BACKGROUND_MODE decides how enqueue() runs one:
* celery - task.delay() on the `ai` queue (production: `celery -A config worker -Q ai`);
* thread - a small in-process pool, so local runs need no broker and the request still returns at once;
* inline - right away, in the caller (tests).
"""

from __future__ import annotations

import contextvars
import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from django.conf import settings
from django.db import close_old_connections

log = logging.getLogger("workers")
_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="background")


def enqueue(task: Any, *args: Any) -> None:
    mode = settings.BACKGROUND_MODE
    if mode == "celery":
        task.delay(*args)
        return
    if mode == "inline":
        task.run(*args)
        return

    def run() -> None:
        try:
            task.run(*args)
        except Exception:
            log.exception("background job failed", extra={"job": task.name})
        finally:
            close_old_connections()

    _pool.submit(contextvars.copy_context().run, run)  # keeps the usage tags and trace id


def enqueue_on_commit(task: Any, *args: Any) -> None:
    """Enqueue once the surrounding transaction commits (so the job sees the data); inline mode runs it now."""
    if settings.BACKGROUND_MODE == "inline":
        enqueue(task, *args)
        return
    from django.db import transaction

    transaction.on_commit(lambda: enqueue(task, *args))
