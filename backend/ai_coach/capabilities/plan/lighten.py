"""A smarter "make it lighter": instead of only shrinking the plan, look at what actually happened.

Options, each previewed before anything changes (pure functions over task dicts; service.py applies one):

* smart          - drop learning tasks a planned proof already covers (the proof shows the skill, so recruiters see
                   it either way), then move missed work into the weeks with spare time
* redistribute   - only move missed work into the remaining weeks' spare time (the end may move out)
* slower_pace    - one hours band lighter (7+ -> 4-6 -> 2-3); every remaining task is re-placed and the end moves
* trim           - drop the remaining low-leverage tasks (never a proof)

A task dict: {id, order, week, minutes, kind, leverage, skills, status}. Only `todo` tasks move.
"""

from __future__ import annotations

from typing import Any

from ai_coach.capabilities.plan.intake import HOURS, LIGHTER

OVERFILL = 1.15  # a week may run 15% over its minutes rather than spill a task into the next


def _load(tasks: list[dict[str, Any]]) -> dict[int, int]:
    load: dict[int, int] = {}
    for t in tasks:
        if t["status"] == "todo":
            load[t["week"]] = load.get(t["week"], 0) + t["minutes"]
    return load


def _end(tasks: list[dict[str, Any]]) -> int:
    return max((t["week"] for t in tasks if t["status"] in ("todo", "done")), default=1)


def _covered_by_proof(tasks: list[dict[str, Any]], current: int) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Remaining learn tasks (not high leverage) whose skills a remaining proof task also covers."""
    proofs = [t for t in tasks if t["status"] == "todo" and t["kind"] == "proof" and t["week"] >= current]
    out = []
    for t in tasks:
        if t["status"] != "todo" or t["kind"] != "learn" or t["leverage"] == "high" or t["week"] < current:
            continue
        need = {s.lower() for s in t["skills"]}
        proof = next((p for p in proofs if need and need <= {s.lower() for s in p["skills"]}
                      and p["week"] >= t["week"]), None)
        if proof is not None:
            out.append((t, proof))
    return out


def _move_missed(tasks: list[dict[str, Any]], current: int, capacity: int) -> list[dict[str, Any]]:
    """Missed tasks (todo, before this week) into the earliest weeks with room, most valuable first."""
    changes = []
    load = _load([t for t in tasks if t["week"] >= current])
    missed = sorted((t for t in tasks if t["status"] == "todo" and t["week"] < current),
                    key=lambda t: (-{"high": 2, "medium": 1, "low": 0}[t["leverage"]], t["order"]))
    for t in missed:
        week = current
        while load.get(week, 0) and load.get(week, 0) + t["minutes"] > capacity * OVERFILL:
            week += 1
        load[week] = load.get(week, 0) + t["minutes"]
        changes.append({"task_id": t["id"], "title": t["title"], "action": "move", "from_week": t["week"],
                        "to_week": week, "reason": "missed - moved into a week with spare time"})
    return changes


def _apply(tasks: list[dict[str, Any]], changes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_id = {c["task_id"]: c for c in changes}
    out = []
    for t in tasks:
        c = by_id.get(t["id"])
        if c is None:
            out.append(t)
        elif c["action"] == "move":
            out.append({**t, "week": c["to_week"]})
        else:
            out.append({**t, "status": "skipped"})
    return out


def _option(oid: str, title: str, summary: str, tasks: list[dict[str, Any]], changes: list[dict[str, Any]],
            target_week: int | None, hours_band: str | None = None) -> dict[str, Any]:
    after = _apply(tasks, changes)
    end = _end(after)
    saved = sum(t["minutes"] for t in tasks if any(c["task_id"] == t["id"] and c["action"] == "skip"
                                                       for c in changes))
    return {"id": oid, "title": title, "summary": summary, "changes": changes, "new_end_week": end,
            "minutes_saved": saved, "hours_band": hours_band,
            "fits_target": target_week is None or end <= target_week}


def options(tasks: list[dict[str, Any]], *, current_week: int, hours_band: str,
            target_week: int | None) -> dict[str, Any]:
    capacity = int(HOURS[hours_band] * 60)
    missed = [t for t in tasks if t["status"] == "todo" and t["week"] < current_week]
    out: list[dict[str, Any]] = []

    swaps = [{"task_id": t["id"], "title": t["title"], "action": "skip", "reason": f"covered by the proof "
              f"\"{p['title']}\""} for t, p in _covered_by_proof(tasks, current_week)]
    if swaps or missed:
        lighter = _apply(tasks, swaps)
        moves = _move_missed(lighter, current_week, capacity)
        n = len(missed)
        summary = (f"Swap {len(swaps)} reading task{'s' if len(swaps) != 1 else ''} for the proof that already "
                   f"shows those skills" if swaps else "No overlap to drop")
        summary += f", and move {n} missed task{'s' if n != 1 else ''} into spare time." if n else "."
        out.append(_option("smart", "Swap in proof, catch up", summary, tasks, swaps + moves, target_week))
    if missed:
        moves = _move_missed(tasks, current_week, capacity)
        out.append(_option("redistribute", "Spread missed work", f"Move {len(missed)} missed task"
                           f"{'s' if len(missed) != 1 else ''} into the remaining weeks; nothing is dropped.",
                           tasks, moves, target_week))
    if hours_band in LIGHTER:
        band = LIGHTER[hours_band]
        out.append(_option("slower_pace", f"Drop to {band} hrs a week", "Same work at a lighter weekly load; "
                           "the end date moves out.", tasks, _replace(tasks, current_week, int(HOURS[band] * 60)),
                           target_week, hours_band=band))
    trims = [{"task_id": t["id"], "title": t["title"], "action": "skip", "reason": "low leverage"}
             for t in tasks if t["status"] == "todo" and t["week"] >= current_week - 1 and t["leverage"] == "low"
             and t["kind"] != "proof"]
    if trims:
        out.append(_option("trim", "Trim the extras", f"Drop {len(trims)} low-leverage task"
                           f"{'s' if len(trims) != 1 else ''}; every proof stays.", tasks, trims, target_week))
    recommended = next((o["id"] for o in out if o["fits_target"] and o["changes"]), out[0]["id"] if out else None)
    return {"current_week": current_week, "missed": len(missed), "end_week": _end(tasks), "target_week": target_week,
            "options": out, "recommended": recommended}


def _replace(tasks: list[dict[str, Any]], current: int, capacity: int) -> list[dict[str, Any]]:
    """Every remaining todo task, in order, from this week at the new weekly minutes."""
    changes, week, used = [], current, 0
    for t in sorted((t for t in tasks if t["status"] == "todo"), key=lambda t: (t["week"] >= current, t["week"],
                                                                                t["order"])):
        if used and used + t["minutes"] > capacity * OVERFILL:
            week, used = week + 1, 0
        used += t["minutes"]
        if week != t["week"]:
            changes.append({"task_id": t["id"], "title": t["title"], "action": "move", "from_week": t["week"],
                            "to_week": week, "reason": "re-paced"})
    return changes
