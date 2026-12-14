"""Granular calendar blocks: each week's tasks become 45-60 minute focus sessions on the candidate's study days, at
their time of day, in their time zone (stored in UTC). Then an iCalendar file any calendar app imports ("Add it to
my calendar") - no calendar account or outside service needed.

Packing rules: a task longer than an hour is split into near-equal sessions of 45-60 minutes; short tasks share a
session up to 60 minutes; at most two sessions on a day.
"""

from __future__ import annotations

import datetime as dt
import math
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

SESSION_MIN, SESSION_MAX = 45, 60
START = {"morning": dt.time(7, 30), "lunch": dt.time(13, 0), "evening": dt.time(19, 30)}


def sessions_for_week(tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """[{minutes, title, task_ids}] for one week's todo tasks, in task order."""
    out: list[dict[str, Any]] = []
    open_: dict[str, Any] | None = None
    for t in tasks:
        m = int(t["minutes"])
        if m > SESSION_MAX:
            if open_:
                out.append(open_)
                open_ = None
            n = math.ceil(m / SESSION_MAX)
            size = max(SESSION_MIN, math.ceil(m / n))
            for i in range(n):
                out.append({"minutes": min(size, SESSION_MAX), "title": f"{t['title']} ({i + 1}/{n})",
                            "task_ids": [t["id"]]})
            continue
        if open_ and open_["minutes"] + m <= SESSION_MAX:
            open_["minutes"] += m
            open_["title"] += f" + {t['title']}"
            open_["task_ids"].append(t["id"])
            continue
        if open_:
            out.append(open_)
        open_ = {"minutes": m, "title": t["title"], "task_ids": [t["id"]]}
    if open_:
        out.append(open_)
    for s in out:  # a short leftover still gets a proper focus block
        s["minutes"] = max(SESSION_MIN, min(SESSION_MAX, s["minutes"]))
        s["title"] = s["title"][:200]
    return out


def _zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def schedule(week: int, sessions: list[dict[str, Any]], *, plan_start: dt.date, days: list[int], time_of_day: str,
             timezone: str) -> list[dict[str, Any]]:
    """Dates and times for one week's sessions: the week runs from plan_start + 7*(week-1); sessions go to the study
    days in turn (twice on a day only when the days run out, an hour and a quarter apart)."""
    zone = _zone(timezone)
    week_start = plan_start + dt.timedelta(weeks=week - 1)
    days = sorted(set(days)) or [0, 2, 4]
    week_days = sorted(week_start + dt.timedelta(days=i) for i in range(7))
    slots = [d for d in week_days if d.weekday() in days]
    start_time = START.get(time_of_day, START["evening"])
    out = []
    for i, s in enumerate(sessions):
        day = slots[i % len(slots)]
        second = i // len(slots)
        local = dt.datetime.combine(day, start_time, tzinfo=zone) + dt.timedelta(minutes=75 * second)
        out.append({**s, "week": week, "starts_at": local.astimezone(dt.UTC)})
    return out


def _esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line: str) -> str:
    """RFC 5545: lines over 75 octets continue on the next line after a space."""
    raw = line.encode("utf-8")
    if len(raw) <= 75:
        return line
    parts: list[str] = []
    cur = b""
    for ch in line:
        b = ch.encode("utf-8")
        if len(cur) + len(b) > (75 if not parts else 74):
            parts.append(cur.decode("utf-8"))
            cur = b""
        cur += b
    parts.append(cur.decode("utf-8"))
    return "\r\n ".join(parts)


def ics(plan_title: str, blocks: list[dict[str, Any]], stamp: dt.datetime | None = None) -> str:
    """blocks: [{id, starts_at (aware), minutes, title, description}]."""
    now = (stamp or dt.datetime.now(dt.UTC)).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//KonnectNXT//AI Coach//EN", "CALSCALE:GREGORIAN",
             "METHOD:PUBLISH", f"X-WR-CALNAME:{_esc(plan_title)}"]
    for b in blocks:
        start = b["starts_at"].astimezone(dt.UTC)
        lines += ["BEGIN:VEVENT", f"UID:{b['id']}@coach.konnectnxt.com", f"DTSTAMP:{now}",
                  f"DTSTART:{start.strftime('%Y%m%dT%H%M%SZ')}", f"DURATION:PT{int(b['minutes'])}M",
                  f"SUMMARY:{_esc(b['title'])}", f"DESCRIPTION:{_esc(b.get('description', ''))}",
                  "BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:Focus session", "TRIGGER:-PT10M", "END:VALARM",
                  "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(line) for line in lines) + "\r\n"
