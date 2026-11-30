"""Development only: give a demo user their plan credits back (the stand-in billing; knxt has its own).

    uv run python manage.py reset_credits asha               # every feature
    uv run python manage.py reset_credits asha --feature interview

Marks the user's held and used credits as released, so the plan allowance (settings.CREDIT_PLANS) is available
again. Nothing else changes: interviews, reports and usage records stay.
"""

from __future__ import annotations

from typing import Any

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError, CommandParser

from standalone.models import QuotaLedger


class Command(BaseCommand):
    help = "Development only: release a demo user's used plan credits."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("username")
        parser.add_argument("--feature", default="", help="only this feature (e.g. interview)")

    def handle(self, *args: Any, **opts: Any) -> None:
        user = get_user_model().objects.filter(username=opts["username"]).first()
        if user is None:
            raise CommandError(f"no user {opts['username']!r} (seed with: manage.py seed_demo)")
        rows = QuotaLedger.objects.filter(user=user).exclude(status=QuotaLedger.Status.RELEASED)
        if opts["feature"]:
            rows = rows.filter(feature=opts["feature"])
        n = rows.update(status=QuotaLedger.Status.RELEASED)
        self.stdout.write(f"released {n} credit holds for {user.username}")
