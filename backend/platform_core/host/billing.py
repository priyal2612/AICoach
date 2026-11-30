"""Credits: hold before paid work, commit when it is delivered, release when it is not.

Two shapes, the same rules:

* `reserve(actor, feature)` - a context manager for work that finishes inside one request (a roadmap, a resume
  review): held on entry, committed on success, released on an exception.
* `hold(actor, feature, quantity, key)` / `commit(hold_id)` / `release(hold_id)` - for work that spans requests (an
  interview: held when it is created, committed when it completes, released if it is cancelled before it starts).
  `key` is an idempotency key: holding again with the same key returns the same hold, so a retried create never
  charges twice.

Inside KonnectNXT these map to knxt.billing.public reserve / commit / release with one Meter per feature
(settings.CREDIT_METERS; the meters need a CCR). Standalone: the QuotaLedger stand-in and settings.CREDIT_PLANS.
Provider usage (tokens, audio seconds, cost) is a separate record kept by the AI gateway; the two reconcile through
the `ref` both carry (see docs/architecture/05-operations.md).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from platform_core import on_knxt
from platform_core.errors import EntitlementExceeded
from platform_core.security.actor import ActorRef, user_id

FEATURES = ("coach", "roadmap", "qna", "resume_check", "resume_build", "interview")


def _check(feature: str) -> None:
    if feature not in FEATURES:
        raise ValueError(f"unknown credit feature {feature!r}")


def hold(actor: ActorRef, feature: str, quantity: int = 1, key: str | None = None) -> str:
    """Hold `quantity` credits; returns the hold id. Raises EntitlementExceeded (402) when the plan has too few."""
    _check(feature)
    if on_knxt():
        from knxt.billing import public as billing
        from knxt.contracts.billing import Meter

        held = billing.reserve(actor, Meter(settings.CREDIT_METERS[feature]), quantity,
                               key or f"{feature}:{uuid.uuid4().hex}")
        return str(held.id)
    from standalone.models import QuotaLedger

    if key:
        existing = QuotaLedger.objects.filter(idempotency_key=key, user_id=user_id(actor)).first()
        if existing is not None:
            return str(existing.pk)
    plan = remaining(actor)["plan"]
    limit, period = settings.CREDIT_PLANS[plan][feature]
    try:
        with transaction.atomic():
            if _used(actor, feature, period) + quantity > limit:
                raise EntitlementExceeded(f"{feature}: {limit} credits per {period} on your plan", feature=feature)
            row = QuotaLedger.objects.create(user_id=user_id(actor), feature=feature, quantity=quantity,
                                             idempotency_key=key or None)
    except IntegrityError:  # the same key, held concurrently
        return str(QuotaLedger.objects.get(idempotency_key=key).pk)
    return str(row.pk)


def commit(actor: ActorRef, hold_id: str) -> None:
    _settle(actor, hold_id, "committed")


def release(actor: ActorRef, hold_id: str) -> None:
    _settle(actor, hold_id, "released")


def _settle(actor: ActorRef, hold_id: str, status: str) -> None:
    """Commit or release once; settling a settled hold again is a no-op (idempotent)."""
    if on_knxt():
        from knxt.billing import public as billing

        (billing.commit if status == "committed" else billing.release)(actor, uuid.UUID(hold_id))
        return
    from standalone.models import QuotaLedger

    QuotaLedger.objects.filter(pk=hold_id, status=QuotaLedger.Status.RESERVED).update(
        status=status, updated_at=timezone.now())


@contextmanager
def reserve(actor: ActorRef, feature: str, quantity: int = 1) -> Iterator[None]:
    """Hold for the block: committed when it succeeds, released when it raises."""
    held = hold(actor, feature, quantity)
    try:
        yield
    except BaseException:
        release(actor, held)
        raise
    commit(actor, held)


def remaining(actor: ActorRef) -> dict[str, Any]:
    """The plan and what is left of each feature this period (standalone; KonnectNXT shows billing's own page)."""
    from standalone.models import Profile

    profile = Profile.objects.filter(user_id=user_id(actor)).first()
    plan = profile.plan if profile and profile.plan in settings.CREDIT_PLANS else "free"
    out = {}
    for feature, (limit, period) in settings.CREDIT_PLANS[plan].items():
        out[feature] = {"limit": limit, "period": period, "remaining": max(0, limit - _used(actor, feature, period))}
    return {"plan": plan, "features": out}


def _window_start(period: str) -> Any:
    now = timezone.now()
    if period == "month":
        return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


def _used(actor: ActorRef, feature: str, period: str) -> int:
    from django.db.models import Sum

    from standalone.models import QuotaLedger

    total = QuotaLedger.objects.filter(
        user_id=user_id(actor), feature=feature,
        status__in=[QuotaLedger.Status.RESERVED, QuotaLedger.Status.COMMITTED],
        created_at__gte=_window_start(period)).aggregate(n=Sum("quantity"))["n"]
    return int(total or 0)
