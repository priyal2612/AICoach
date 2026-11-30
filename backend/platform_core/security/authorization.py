"""Boundary checks every module applies to its own data: rows are found through their owner (another user's row is
404, never 403, so ids leak nothing)."""

from __future__ import annotations

from typing import Any

from django.db.models import Manager, Model, QuerySet

from platform_core.errors import NotFound
from platform_core.security.actor import ActorRef, user_id


def owned[M: Model](qs: Manager[M] | QuerySet[M], actor: ActorRef, **kw: Any) -> M:
    obj = qs.filter(user_id=user_id(actor), **kw).first()
    if obj is None:
        raise NotFound()
    return obj
