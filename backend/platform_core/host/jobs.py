"""Open jobs: knxt.jobs.public (list_open_jobs, get_job_card) inside KonnectNXT, the stand-in Job model standalone."""

from __future__ import annotations

import uuid
from typing import Any

from platform_core import on_knxt
from platform_core.host.types import JobRef
from platform_core.security.actor import ActorRef


def recent(actor: ActorRef, limit: int = 30) -> list[JobRef]:
    if on_knxt():
        from knxt.jobs import public as jobs

        return [_from_card(c) for c in jobs.list_open_jobs(actor, limit=limit)]
    from standalone.models import Job

    return [_from_model(j) for j in Job.objects.order_by("-created_at")[:limit]]


def get(actor: ActorRef, job_id: str) -> JobRef | None:
    try:
        key = uuid.UUID(str(job_id))
    except ValueError:
        return None
    if on_knxt():
        from knxt.jobs import public as jobs

        card = jobs.get_job_card(actor, key)
        return _from_card(card) if card is not None else None
    from standalone.models import Job

    job = Job.objects.filter(pk=key).first()
    return _from_model(job) if job else None


def search(actor: ActorRef, query: str, limit: int = 8) -> list[JobRef]:
    """Jobs whose title or text mention any word of `query` (KonnectNXT: its open jobs, filtered the same way)."""
    words = [w.lower() for w in str(query)[:80].split() if len(w) > 2]
    pool = recent(actor, limit=200)
    if not words:
        return pool[:limit]
    return [j for j in pool if any(w in f"{j.title} {j.description}".lower() for w in words)][:limit]


def _from_model(job: Any) -> JobRef:
    return JobRef(id=str(job.pk), title=job.title, company=job.company, location=job.location,
                  description=job.description)


def _from_card(card: Any) -> JobRef:
    """JobCard has no free text: the fit check parses a description built from its skills and years."""
    years = f"{card.min_years}+ years. " if card.min_years else ""
    text = (f"{card.title}\n{years}Must have: {', '.join(card.must_skills)}. "
            f"Nice to have: {', '.join(card.nice_skills)}.")
    return JobRef(id=str(card.id), title=card.title, location=", ".join(card.locations), description=text)
