"""Counters and timings as log lines (`metric` events) that a log-based metrics pipeline (Cloud Logging) turns into
dashboards. Names are dotted and stable: interview.sessions.created, interview.turn.latency_ms, coach.route.<mode>."""

from __future__ import annotations

import logging
from typing import Any

log = logging.getLogger("platform.metrics")


def incr(name: str, value: int = 1, **tags: Any) -> None:
    log.info("metric", extra={"metric": name, "kind": "counter", "value": value, **tags})


def observe(name: str, value: float, **tags: Any) -> None:
    log.info("metric", extra={"metric": name, "kind": "histogram", "value": value, **tags})
