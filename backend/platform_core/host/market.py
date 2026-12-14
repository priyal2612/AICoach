"""Market data the coach reads: pay benchmarks and what open jobs ask for.

* benchmark(): knxt.market.public.get_benchmark (Pay Pulse: CTC percentiles of a 20+ cohort, in paise) inside
  KonnectNXT; standalone, a small sample table (standalone/market.py), marked as sample data.
* demand(): hiring expectations measured on the host's open jobs (knxt.jobs.public through host.jobs): how many
  postings for the role mention each skill, and the years they ask for. The same code on both hosts.
"""

from __future__ import annotations

import re
import statistics

from pydantic import BaseModel

from platform_core import on_knxt
from platform_core.host import jobs, skills
from platform_core.security.actor import ActorRef


class PayBand(BaseModel):
    title: str
    location: str | None = None
    years: int | None = None
    p25: int | None = None  # rupees a year
    p50: int | None = None
    p75: int | None = None
    cohort_size: int = 0
    estimate_only: bool = True  # too few data points to show numbers
    source: str = ""  # "pay_pulse" | "sample"


class SkillDemand(BaseModel):
    name: str
    share: float  # 0-1: the share of matching postings that mention it
    postings: int


class Demand(BaseModel):
    role: str
    postings: int  # open jobs that match the role
    skills: list[SkillDemand] = []
    median_years: float | None = None
    titles: list[str] = []  # the matching job titles, most common first


def benchmark(actor: ActorRef, title: str, location: str | None = None, years: int | None = None) -> PayBand:
    if on_knxt():
        from knxt.market import public as market

        b = market.get_benchmark(actor, title, location, years)
        rupees = [None if v is None else v // 100 for v in (b.p25_paise, b.p50_paise, b.p75_paise)]
        return PayBand(title=b.title, location=b.location, years=b.years, p25=rupees[0], p50=rupees[1],
                       p75=rupees[2], cohort_size=b.cohort_size, estimate_only=b.estimate_only, source="pay_pulse")
    from standalone import market as sample

    return sample.benchmark(title, location, years)


YEARS = re.compile(r"(\d{1,2})\s*\+?\s*(?:-\s*\d{1,2}\s*)?(?:years|yrs)", re.I)


def demand(actor: ActorRef, role: str, extra_terms: list[str] | None = None, limit: int = 200) -> Demand:
    """What open jobs for `role` ask for. `extra_terms` (e.g. "Mentoring", "Stakeholder management") are counted by
    plain mention, for skills the skills dictionary doesn't know."""
    words = [w for w in re.findall(r"[a-z]+", role.lower()) if len(w) > 2 and w not in {"senior", "junior", "lead"}]
    pool = jobs.recent(actor, limit=limit)
    matching = [j for j in pool if words and all(w in j.title.lower() for w in words)] or \
               [j for j in pool if words and any(w in j.title.lower() for w in words)]
    counts: dict[str, int] = {}
    years: list[int] = []
    for j in matching:
        text = f"{j.title}\n{j.description}"
        found = {s for s in skills.find_skills(text)}
        found |= {t for t in (extra_terms or []) if t and _mentions(text, t)}
        for name in found:
            counts[name] = counts.get(name, 0) + 1
        m = YEARS.search(j.description)
        if m:
            years.append(int(m.group(1)))
    n = len(matching)
    titles: dict[str, int] = {}
    for j in matching:
        titles[j.title] = titles.get(j.title, 0) + 1
    return Demand(role=role, postings=n,
                  skills=sorted((SkillDemand(name=k, share=round(v / n, 2), postings=v) for k, v in counts.items()),
                                key=lambda d: (-d.share, d.name)) if n else [],
                  median_years=statistics.median(years) if years else None,
                  titles=[t for t, _ in sorted(titles.items(), key=lambda kv: -kv[1])][:5])


def _mentions(text: str, term: str) -> bool:
    """A loose mention: every significant word of the term appears (\"design critique\" matches \"critique the
    design\")."""
    low = text.lower()
    words = [w for w in re.findall(r"[a-z]+", term.lower()) if len(w) > 3] or [term.lower()]
    return all(w[:6] in low for w in words)
