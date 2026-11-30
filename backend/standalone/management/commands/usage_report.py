"""What the AI calls used and cost, from UsageRecord (written by the gateway for every provider call).

    python manage.py usage_report                         # today, by task
    python manage.py usage_report --days 7 --by model     # the last 7 days, by model
    python manage.py usage_report --by ref                # per interview / chat session
    python manage.py usage_report --ref interview:<id>    # one interview, by model

Costs exclude GST. Sarvam is priced in rupees for SARVAM_PLAN (standalone/ai/pricing.py); LLM costs are LiteLLM's,
in dollars, shown in rupees at USD_INR.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Any

from django.core.management.base import BaseCommand, CommandParser
from django.utils import timezone

from standalone.ai import pricing
from standalone.models import UsageRecord

GROUPS = ("task", "model", "provider", "day", "ref", "user")


class Command(BaseCommand):
    help = "AI usage and cost (tokens, characters, audio seconds, INR and USD) from the usage records."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--days", type=int, default=1, help="how many days back, today included (default 1)")
        parser.add_argument("--by", choices=GROUPS, default=None, help="group rows by (default: task; model with --ref)")
        parser.add_argument("--ref", default="", help='only the calls of one object, e.g. "interview:<id>"')

    def handle(self, *args: Any, **opts: Any) -> None:
        rows = UsageRecord.objects.all()
        if opts["ref"]:
            rows = rows.filter(ref=opts["ref"])
            since = None
        else:
            since = timezone.localdate() - dt.timedelta(days=max(opts["days"], 1) - 1)
            rows = rows.filter(created_at__date__gte=since)
        by = opts["by"] or ("model" if opts["ref"] else "task")
        groups: dict[str, dict[str, Any]] = {}
        for r in rows.order_by("created_at"):
            key = {"task": r.task, "model": r.model, "provider": r.provider, "ref": r.ref or "-",
                   "user": str(r.user_id or "-"), "day": timezone.localtime(r.created_at).date().isoformat()}[by]
            g = groups.setdefault(key, {"calls": 0, "failed": 0, "tin": 0, "tout": 0, "chars": 0, "secs": 0,
                                        "ms": 0, "inr": Decimal(0), "usd": Decimal(0)})
            g["calls"] += 1
            g["failed"] += r.outcome != "ok"
            g["tin"] += r.input_tokens
            g["tout"] += r.output_tokens
            g["chars"] += r.characters
            g["secs"] += pricing.billed_seconds(r.audio_ms)
            g["ms"] += r.latency_ms
            g["inr"] += r.cost_inr
            g["usd"] += r.cost_usd
        scope = f"ref {opts['ref']}" if opts["ref"] else f"since {since}"
        self.stdout.write(f"AI usage, {scope}, by {by}. Sarvam plan: {pricing.plan()}; "
                          f"USD/INR {pricing.usd_inr()}; costs exclude GST.\n")
        if not groups:
            self.stdout.write("No AI calls recorded.")
            return
        head = (f"{by:<44} {'calls':>6} {'fail':>4} {'tok in':>9} {'tok out':>8} {'chars':>8} {'audio':>7} "
                f"{'avg ms':>7} {'INR':>10} {'USD':>9}")
        self.stdout.write(head)
        self.stdout.write("-" * len(head))
        total = {"calls": 0, "failed": 0, "tin": 0, "tout": 0, "chars": 0, "secs": 0, "ms": 0, "inr": Decimal(0),
                 "usd": Decimal(0)}
        for key, g in sorted(groups.items(), key=lambda kv: kv[1]["inr"], reverse=True):
            self.stdout.write(self._line(key, g))
            for k in total:
                total[k] += g[k]
        self.stdout.write("-" * len(head))
        self.stdout.write(self._line("TOTAL", total))

    @staticmethod
    def _line(key: str, g: dict[str, Any]) -> str:
        audio = f"{g['secs'] // 60}:{g['secs'] % 60:02d}" if g["secs"] else "-"
        avg = g["ms"] // g["calls"] if g["calls"] else 0
        return (f"{key[:44]:<44} {g['calls']:>6} {g['failed']:>4} {g['tin']:>9} {g['tout']:>8} {g['chars']:>8} "
                f"{audio:>7} {avg:>7} {g['inr']:>10.2f} {g['usd']:>9.4f}")
