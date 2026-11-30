"""Domain events through a transactional outbox (as knxt.core.events, ADR-0007).

    publish(name, key, payload)   inside the same transaction as the change it announces; `key` makes it unique,
                                  so publishing the same fact twice stores one event (idempotent).
    @subscribe(name)              a handler in another module; it receives the payload dict.
    dispatch_pending()            delivers pending events (the background worker runs it; tests run it inline).

Delivery is at-least-once: handlers must be idempotent. A handler error marks the event for retry, up to
MAX_ATTEMPTS, then `failed` (visible to operators; see docs/runbooks).
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Callable
from typing import Any

from django.conf import settings
from django.db import transaction

from platform_core.models import OutboxEvent

log = logging.getLogger(__name__)
MAX_ATTEMPTS = 5
Handler = Callable[[dict[str, Any]], None]
_HANDLERS: dict[str, list[Handler]] = defaultdict(list)


def subscribe(name: str) -> Callable[[Handler], Handler]:
    def register(fn: Handler) -> Handler:
        if fn not in _HANDLERS[name]:
            _HANDLERS[name].append(fn)
        return fn
    return register


def publish(name: str, key: str, payload: dict[str, Any]) -> None:
    """Store the event; it is delivered after the surrounding transaction commits."""
    _, created = OutboxEvent.objects.get_or_create(key=key, defaults={"name": name, "payload": payload})
    mode = getattr(settings, "OUTBOX_DISPATCH", "on_commit")
    if created and mode == "on_commit":
        transaction.on_commit(dispatch_pending)
    elif created and mode == "inline":  # tests: deliver right away
        dispatch_pending()


def dispatch_pending(limit: int = 100) -> int:
    """Deliver pending events, oldest first. Returns how many were delivered."""
    delivered = 0
    for event in OutboxEvent.objects.filter(status=OutboxEvent.Status.PENDING).order_by("created_at")[:limit]:
        claimed = OutboxEvent.objects.filter(pk=event.pk, status=OutboxEvent.Status.PENDING,
                                             attempts=event.attempts).update(attempts=event.attempts + 1)
        if not claimed:  # another worker took it
            continue
        try:
            for handler in _HANDLERS.get(event.name, []):
                handler(event.payload)
        except Exception as exc:
            log.exception("event handler failed", extra={"event": event.name, "key": event.key})
            status = OutboxEvent.Status.FAILED if event.attempts + 1 >= MAX_ATTEMPTS else OutboxEvent.Status.PENDING
            OutboxEvent.objects.filter(pk=event.pk).update(status=status, last_error=str(exc)[:300])
            continue
        OutboxEvent.objects.filter(pk=event.pk).update(status=OutboxEvent.Status.DELIVERED)
        delivered += 1
    return delivered
