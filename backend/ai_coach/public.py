"""AI Coach's public interface for other modules (import-linter: modules talk through public.py only). Every
function takes the acting ActorRef first and returns plain contracts."""

from __future__ import annotations

from typing import Any

from ai_coach.models import Roadmap
from platform_core.security.actor import ActorRef, user_id


def active_roadmaps(actor: ActorRef, limit: int = 5) -> list[dict[str, Any]]:
    """The candidate's latest roadmaps with progress (e.g. for a profile or dashboard module)."""
    out = []
    for r in Roadmap.objects.filter(user_id=user_id(actor)).order_by("-created_at")[:limit]:
        steps = list(r.steps.all())
        out.append({"id": str(r.pk), "goal": r.goal, "weeks": r.weeks,
                    "done": sum(s.status == "done" for s in steps), "total": len(steps)})
    return out
