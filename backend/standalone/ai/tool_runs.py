"""Tool runs: one row per use of an AI career tool, and its AI calls with what they cost.

A run is opened by the coach's module views (coach/modules/base.py). Every AI call made inside it - including calls
made later in a background thread that copied the context, such as the resume review - carries the run's id on its
UsageRecord, so a run's cost is added up when it is read, never stored twice. Nothing here holds what anyone said.
"""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import Any

from standalone.ai import pricing

log = logging.getLogger("standalone.ai.tools")


def record(*, run_id: str, user_id: Any, module: str, action: str, http_status: int, error_code: str = "",
           latency_ms: int, streamed: bool = False) -> None:
    """Store the run and log one line with what its AI calls (finished so far) used and cost."""
    from standalone.models import ToolRun

    status = "ok" if http_status < 400 else "error"
    ToolRun.objects.create(id=run_id, user_id=user_id, module=module, action=action, status=status,
                           http_status=http_status, error_code=error_code[:40], latency_ms=latency_ms,
                           streamed=streamed)
    cost = totals(_calls([run_id]).get(run_id, []))
    log.info("tool run", extra={"tool_run": run_id, "tool": module, "action": action, "status": status,
                                "http_status": http_status, "error_code": error_code, "latency_ms": latency_ms,
                                "streamed": streamed, "user_id": str(user_id or ""), "llm_calls": cost["calls"],
                                "models": ",".join(cost["models"]), "input_tokens": cost["input_tokens"],
                                "output_tokens": cost["output_tokens"], "cost_usd": f"{cost['cost_usd']:.6f}",
                                "cost_inr": f"{cost['cost_inr']:.4f}"})


def _calls(run_ids: list[str]) -> dict[str, list[dict[str, Any]]]:
    from standalone.models import UsageRecord

    out: dict[str, list[dict[str, Any]]] = {}
    for r in UsageRecord.objects.filter(tool_run__in=run_ids).order_by("created_at"):
        out.setdefault(r.tool_run, []).append({
            "at": r.created_at, "task": r.task, "prompt_version": r.prompt_version, "kind": r.kind, "model": r.model,
            "provider": r.provider, "input_tokens": r.input_tokens, "output_tokens": r.output_tokens,
            "characters": r.characters, "audio_ms": r.audio_ms, "latency_ms": r.latency_ms, "attempts": r.attempts,
            "outcome": r.outcome, "error_code": r.error_code, "cost_usd": r.cost_usd, "cost_inr": r.cost_inr})
    return out


def totals(calls: list[dict[str, Any]]) -> dict[str, Any]:
    """Calls, tokens and cost; the cost in both currencies (LLMs bill in dollars, Sarvam in rupees)."""
    usd = sum((c["cost_usd"] for c in calls), Decimal(0))
    inr = sum((c["cost_inr"] for c in calls), Decimal(0))
    usd_all = usd + sum((pricing.to_usd(c["cost_inr"]) for c in calls if c["cost_inr"] and not c["cost_usd"]),
                        Decimal(0))
    inr_all = inr + sum((pricing.to_inr(c["cost_usd"]) for c in calls if c["cost_usd"] and not c["cost_inr"]),
                        Decimal(0))
    return {"calls": len(calls), "models": sorted({c["model"] for c in calls}),
            "input_tokens": sum(c["input_tokens"] for c in calls),
            "output_tokens": sum(c["output_tokens"] for c in calls),
            "cost_usd": float(round(usd_all, 6)), "cost_inr": float(round(inr_all, 4))}


def history(user_id: Any, module: str = "", limit: int = 50) -> dict[str, Any]:
    """The user's latest tool runs (optionally one module's) with their AI calls, and totals per module."""
    from standalone.models import ToolRun

    rows = ToolRun.objects.filter(user_id=user_id)
    if module:
        rows = rows.filter(module=module)
    runs = list(rows.order_by("-created_at")[:limit])
    calls = _calls([str(r.pk) for r in runs])
    out: list[dict[str, Any]] = []
    by_module: dict[str, dict[str, Any]] = {}
    for r in runs:
        mine = calls.get(str(r.pk), [])
        t = totals(mine)
        out.append({"id": str(r.pk), "module": r.module, "action": r.action, "status": r.status,
                    "http_status": r.http_status, "error_code": r.error_code, "latency_ms": r.latency_ms,
                    "streamed": r.streamed, "created_at": r.created_at, "totals": t,
                    "calls": [{**c, "cost_usd": float(c["cost_usd"]), "cost_inr": float(c["cost_inr"])}
                              for c in mine]})
        m = by_module.setdefault(r.module, {"runs": 0, "calls": 0, "input_tokens": 0, "output_tokens": 0,
                                            "cost_usd": 0.0, "cost_inr": 0.0})
        m["runs"] += 1
        for k in ("calls", "input_tokens", "output_tokens", "cost_usd", "cost_inr"):
            m[k] += t[k]
    for m in by_module.values():
        m["cost_usd"], m["cost_inr"] = round(m["cost_usd"], 6), round(m["cost_inr"], 4)
    return {"runs": out, "by_module": by_module, "usd_inr": float(pricing.usd_inr()), "gst": "excluded"}
