"""People who can refer the candidate: knxt.profiles.public.list_referrers(actor, company) inside KonnectNXT (members
who work at the company and opted in); standalone, none. Only a count and headlines - never names or contacts."""

from __future__ import annotations

from pydantic import BaseModel

from platform_core import on_knxt
from platform_core.security.actor import ActorRef


class Referrers(BaseModel):
    company: str
    count: int = 0
    headlines: list[str] = []


def referrers(actor: ActorRef, company: str) -> Referrers:
    if not company.strip():
        return Referrers(company=company)
    if on_knxt():
        from knxt.profiles import public as profiles

        cards = profiles.list_referrers(actor, company)
        return Referrers(company=company, count=len(cards), headlines=[c.headline for c in cards if c.headline][:3])
    return Referrers(company=company)
