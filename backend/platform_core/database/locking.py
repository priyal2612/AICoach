"""Optimistic concurrency: every mutable aggregate (an interview session, a conversation) carries a `version`.
A change states the version it was based on; if another change landed first, it is rejected (409) instead of
silently overwriting it. Writers that must not interleave also lock the row (select_for_update) for the update."""

from __future__ import annotations

from typing import Any

from django.db import models
from django.db.models import F
from django.utils import timezone

from platform_core.errors import Conflict


def bump_version[M: models.Model](obj: M, expected: int, **changes: Any) -> M:
    """Apply `changes` only if the row is still at `expected`; increments the version. Raises Conflict when stale."""
    model = type(obj)
    updated = model._default_manager.filter(pk=obj.pk, version=expected).update(  # type: ignore[attr-defined]
        version=F("version") + 1, updated_at=timezone.now(), **changes)
    if not updated:
        raise Conflict("This was changed by another request; reload and try again.", reason="stale_version")
    obj.refresh_from_db()
    return obj
