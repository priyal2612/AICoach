"""Readiness impact preview: how far the candidate's evidence matches each target role today, and how much each
planned proof item would move that - so the candidate does the items that matter most first.

Alignment for a role = the weighted share of its requirements the candidate covers (0-100). Requirements and their
weights come from the plan's recruiter-ranked gaps and from what open jobs for the role ask for. Coverage of a skill
is the strongest evidence for it:

    done proof task      1.0   (verified: there is an artifact to show)
    done practice/drill  0.7
    done learn task      0.5
    profile skill        advanced 0.8, intermediate 0.6, beginner 0.3, level unknown 0.5 (self-reported)
"""

from __future__ import annotations

from typing import Any

from platform_core.host import skills

DONE_WEIGHT = {"proof": 1.0, "practice": 0.7, "drill": 0.7, "learn": 0.5, "outreach": 0.0}
LEVEL = {"advanced": 0.8, "intermediate": 0.6, "beginner": 0.3, "": 0.5}


def key(name: str) -> str:
    return skills.normalize(name) or name.strip().lower()


def coverage(profile_skills: list[dict[str, Any]], tasks: list[dict[str, Any]]) -> dict[str, float]:
    cov: dict[str, float] = {}
    for s in profile_skills:
        k = key(s.get("name", ""))
        if k:
            cov[k] = max(cov.get(k, 0), LEVEL.get(s.get("level", ""), 0.5))
    for t in tasks:
        if t["status"] == "done":
            for name in t["skills"]:
                cov[key(name)] = max(cov.get(key(name), 0), DONE_WEIGHT.get(t["kind"], 0.5))
    return cov


def alignment(requirements: list[dict[str, Any]], cov: dict[str, float]) -> float:
    total = sum(r["weight"] for r in requirements)
    if not total:
        return 0.0
    return round(100 * sum(r["weight"] * cov.get(key(r["name"]), 0) for r in requirements) / total, 1)


def preview(roles: list[dict[str, Any]], profile_skills: list[dict[str, Any]],
            tasks: list[dict[str, Any]], limit: int = 8) -> dict[str, Any]:
    cov = coverage(profile_skills, tasks)
    now = {r["title"]: alignment(r["requirements"], cov) for r in roles}
    items = []
    for t in tasks:
        if t["status"] != "todo" or t["kind"] in ("outreach",) or not t["skills"]:
            continue
        after = dict(cov)
        for name in t["skills"]:
            after[key(name)] = max(after.get(key(name), 0), DONE_WEIGHT.get(t["kind"], 0.5))
        deltas = [{"role": r["title"], "delta": round(alignment(r["requirements"], after) - now[r["title"]], 1)}
                  for r in roles]
        best = max((d["delta"] for d in deltas), default=0)
        if best > 0:
            items.append({"task_id": t["id"], "title": t["title"], "kind": t["kind"], "week": t["week"],
                          "deltas": deltas, "best_delta": best})
    items.sort(key=lambda i: (-i["best_delta"], i["week"]))
    out_roles = []
    for r in roles:
        reqs = sorted(r["requirements"], key=lambda q: -q["weight"])
        out_roles.append({"title": r["title"], "alignment": now[r["title"]],
                          "verified": [q["name"] for q in reqs if cov.get(key(q["name"]), 0) >= 1.0],
                          "missing": [q["name"] for q in reqs if cov.get(key(q["name"]), 0) < 0.5][:4]})
    return {"roles": out_roles, "items": items[:limit]}
