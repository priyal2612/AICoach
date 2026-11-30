"""knxt.contracts.actor.ActorRef: who is calling. The first argument of every coach service, as in KonnectNXT."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from uuid import UUID

from coach.platform import on_knxt

if TYPE_CHECKING or not on_knxt():
    from standalone.contracts import ActorRef
else:
    from knxt.contracts.actor import ActorRef

__all__ = ["ActorRef", "actor_from_request", "user_id"]


def actor_from_request(request: Any) -> ActorRef:
    """The signed-in user as an ActorRef (knxt.core.context.actor_from_request inside KonnectNXT)."""
    if on_knxt():
        from knxt.core.context import actor_from_request as knxt_actor

        return knxt_actor(request)  # type: ignore[no-any-return]
    return ActorRef.user(request.user.pk, ip=request.META.get("REMOTE_ADDR"))


def user_id(actor: ActorRef) -> UUID:
    """The signed-in user behind `actor`. The coach is for candidates: guests and system actors are refused."""
    if not actor.is_user or actor.id is None:
        from coach.platform.core import PermissionDenied

        raise PermissionDenied("The coach needs a signed-in candidate.")
    return actor.id
