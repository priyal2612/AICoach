"""Access audit: every opening of sensitive material (recordings, proctoring flags, reports) and every deletion is
recorded with who, what and why. Reviewers can read it; nobody can edit it through the API."""

from __future__ import annotations

from platform_core.models import AccessAudit
from platform_core.security.actor import ActorRef


def record(actor: ActorRef, action: str, resource: str, reason: str = "") -> None:
    AccessAudit.objects.create(actor_id=actor.id, actor_kind=str(actor.kind), action=action, resource=resource,
                               reason=reason[:200])
