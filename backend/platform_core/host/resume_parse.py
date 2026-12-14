"""A resume's text as profile facts: the summary, roles, projects and certifications - deterministic, no model.

KonnectNXT profiles already carry these as sections (ProfileDocument). A standalone profile has only the resume's
text, so this reads its headings and lines. It is best-effort: a line it can't place is left out, never invented.
The name line and contact lines are dropped; the caller still redacts the rest (emails, phones, pay).
"""

from __future__ import annotations

import re
from typing import Any

HEADINGS = {
    "about": r"summary|profile|objective|about( me)?|professional summary",
    "experience": r"(work |professional )?experience|employment( history)?|work history|internships?",
    "projects": r"(key |selected |personal )?projects?",
    "certifications": r"certifications?|certificates?|licen[cs]es( (and|&) certifications)?",
    "education": r"education|academics?",
    "skills": r"(technical |key |core )?skills|tech stack|technologies",
    "other": r"achievements|awards|honou?rs|languages|interests|hobbies|publications|volunteering|references",
}
HEADING = {k: re.compile(rf"^\s*({rx})\s*:?\s*$", re.I) for k, rx in HEADINGS.items()}
BULLET = re.compile(r"^\s*[-•*▪●◦·]\s*")
CONTACT = re.compile(r"\b(contact|e-?mail|phone|mobile|linkedin\.com|github\.com)\b|@", re.I)
PHONE = re.compile(r"\+?\d[\d\s().-]{8,}\d")  # a phone has 10-15 digits; a date range like "2019 - 2021" has 8
YEAR = r"(?:19|20)\d{2}"
DATES = re.compile(rf"\(?\s*((?:[A-Za-z]{{3,9}}\.?\s+)?{YEAR})\s*(?:[-\u2013\u2014]|to)\s*"
                   rf"((?:[A-Za-z]{{3,9}}\.?\s+)?{YEAR}|present|current|now|till date)\s*\)?", re.I)
ONE_DATE = re.compile(rf"[\s,(|-]*\(?\s*((?:[A-Za-z]{{3,9}}\.?\s+)?{YEAR})\s*\)?\s*$")
SPLIT = re.compile(r"\s+(?:at|@)\s+|,\s+|\s+[|\u2013\u2014-]\s+")
NAME = re.compile(r"^[A-Z][a-zA-Z.'-]+(?:\s+[A-Z][a-zA-Z.'-]+){1,3}$")

LIMITS = {"experience": 8, "projects": 6, "certifications": 8}
SUMMARY_CHARS = 300


def strip_identity(text: str) -> str:
    """The resume without its name line (a first line that is only a name) and contact lines."""
    lines = (text or "").splitlines()
    first = next((i for i, line in enumerate(lines) if line.strip()), None)
    if first is not None and NAME.match(lines[first].strip()):
        lines = lines[:first] + lines[first + 1:]
    return "\n".join(line for line in lines if not _contact(line))


def _contact(line: str) -> bool:
    return bool(CONTACT.search(line)) or any(10 <= sum(c.isdigit() for c in m.group()) <= 15
                                             for m in PHONE.finditer(line))


def _item(line: str) -> dict[str, Any]:
    text = line.strip().strip("•").strip()
    start = end = ""
    current = False
    m = DATES.search(text)
    if m:
        start, end = m.group(1).strip(), m.group(2).strip()
        current = end.lower() in ("present", "current", "now", "till date")
        text = (text[: m.start()] + text[m.end():]).strip(" ,|-\u2013\u2014()")
    else:  # one date, as a certificate's year: "Coursera (2020)", "Coursera, Mar 2020"
        one = ONE_DATE.search(text)
        if one:
            start = one.group(1).strip()
            text = text[: one.start()].strip(" ,|-\u2013\u2014()")
    parts = [p.strip() for p in SPLIT.split(text, maxsplit=1) if p.strip()]
    title = parts[0] if parts else text
    org = parts[1] if len(parts) > 1 else ""
    return {"title": title[:120], "org": org[:120], "start": start, "end": "" if current else end,
            "current": current, "summary": ""}


def _add(item: dict[str, Any], text: str) -> None:
    text = BULLET.sub("", text).strip()
    if text:
        joined = f"{item['summary']}; {text}" if item["summary"] else text
        item["summary"] = joined[:SUMMARY_CHARS]


def parse(text: str) -> dict[str, Any]:
    """{about, experience, projects, certifications}: lists of {title, org, start, end, current, summary}."""
    out: dict[str, Any] = {"about": "", "experience": [], "projects": [], "certifications": []}
    section = ""
    about: list[str] = []
    for raw in strip_identity(text).splitlines():
        line = raw.strip()
        if not line:
            continue
        heading = next((k for k, rx in HEADING.items() if rx.match(line)), None)
        if heading:
            section = heading
            continue
        if section == "about":
            about.append(line)
        elif section in LIMITS:
            items = out[section]
            if BULLET.match(raw) and items:
                _add(items[-1], line)
            elif len(items) < LIMITS[section]:
                items.append(_item(line))
    out["about"] = " ".join(about)[:600]
    return out
