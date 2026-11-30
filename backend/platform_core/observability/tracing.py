"""Tracing as structured log lines: `with span("coach.router", conversation=id):` logs one line when the block ends,
with its duration, outcome and the request's trace id (set by the request middleware, or a new one). In production
the same names become OpenTelemetry spans; graph nodes, service calls and model calls all use span()."""

from __future__ import annotations

import contextvars
import logging
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

log = logging.getLogger("platform.trace")
TRACE_ID: contextvars.ContextVar[str] = contextvars.ContextVar("trace_id", default="")


def trace_id() -> str:
    current = TRACE_ID.get()
    if not current:
        current = uuid.uuid4().hex[:16]
        TRACE_ID.set(current)
    return current


@contextmanager
def span(name: str, **fields: Any) -> Iterator[dict[str, Any]]:
    """Time a block. Add result fields to the yielded dict; they are logged with it."""
    started, extra = time.monotonic(), dict(fields)
    outcome = "ok"
    try:
        yield extra
    except Exception as exc:
        outcome = type(exc).__name__
        raise
    finally:
        log.info("span", extra={"span": name, "trace_id": trace_id(), "outcome": outcome,
                                "ms": int((time.monotonic() - started) * 1000), **extra})
