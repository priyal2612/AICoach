"""Plan allowances: reserve before a paid run, commit after success, release on failure.

Inside KonnectNXT: knxt.billing.public reserve / commit / release, one Meter per coach feature (settings.COACH_METERS;
the meters need a CCR). Standalone: the QuotaLedger stand-in with the per-plan limits in settings.COACH_PLANS.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from coach.platform import on_knxt
from coach.platform.actor import ActorRef, user_id
from coach.platform.core import EntitlementExceeded

FEATURES = ("chat", "roadmap", "practice", "interview", "fit", "resume")


@contextmanager
def reserve(actor: ActorRef, feature: str) -> Iterator[None]:
    """Hold one unit of `feature` for the block. Raises EntitlementExceeded (402) when the plan's allowance is used."""
    if feature not in FEATURES:
        raise ValueError(f"unknown coach feature {feature!r}")
    if on_knxt():
        with _knxt_reserve(actor, feature):
            yield
        return
    with _standalone_reserve(actor, feature):
        yield


def remaining(actor: ActorRef) -> dict[str, Any]:
    """The plan and what is left of each feature this period (standalone; KonnectNXT shows billing's own page)."""
    from standalone.models import Profile

    profile = Profile.objects.filter(user_id=user_id(actor)).first()
    plan = profile.plan if profile and profile.plan in settings.COACH_PLANS else "free"
    out = {}
    for feature, (limit, period) in settings.COACH_PLANS[plan].items():
        out[feature] = {"limit": limit, "period": period, "remaining": max(0, limit - _used(actor, feature, period))}
    return {"plan": plan, "features": out}


# ---- KonnectNXT
@contextmanager
def _knxt_reserve(actor: ActorRef, feature: str) -> Iterator[None]:
    from knxt.billing import public as billing
    from knxt.contracts.billing import Meter

    held = billing.reserve(actor, Meter(settings.COACH_METERS[feature]), 1, f"coach:{feature}:{uuid.uuid4().hex}")
    try:
        yield
    except BaseException:
        billing.release(actor, held.id)
        raise
    billing.commit(actor, held.id)


# ---- standalone
def _window_start(period: str) -> Any:
    now = timezone.now()
    if period == "month":
        return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


def _used(actor: ActorRef, feature: str, period: str) -> int:
    from standalone.models import QuotaLedger

    return QuotaLedger.objects.filter(
        user_id=user_id(actor), feature=feature,
        status__in=[QuotaLedger.Status.RESERVED, QuotaLedger.Status.COMMITTED],
        created_at__gte=_window_start(period)).count()


@contextmanager
def _standalone_reserve(actor: ActorRef, feature: str) -> Iterator[None]:
    from standalone.models import QuotaLedger

    plan = remaining(actor)["plan"]
    limit, period = settings.COACH_PLANS[plan][feature]
    with transaction.atomic():
        if _used(actor, feature, period) >= limit:
            raise EntitlementExceeded(f"{feature}: {limit} per {period} on your plan", feature=feature)
        row = QuotaLedger.objects.create(user_id=user_id(actor), feature=feature)
    try:
        yield
    except BaseException:
        row.status = QuotaLedger.Status.RELEASED
        row.save(update_fields=["status", "updated_at"])
        raise
    row.status = QuotaLedger.Status.COMMITTED
    row.save(update_fields=["status", "updated_at"])
