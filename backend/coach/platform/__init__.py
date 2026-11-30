"""The coach's only seam to its host. Nothing else in the coach imports `standalone` or `knxt`.

Every name here has the signature of the knxt-platform contract it stands for (docs/PLATFORM_ALIGNMENT.md):
`ai` = knxt.ai.public, `core` = knxt.core, `actor` = knxt.contracts.actor, and `profiles`, `jobs`, `billing` adapt
the profiles, jobs and billing apps' public.py. `settings.COACH_PLATFORM` picks the host: "standalone" or "knxt".
"""

from __future__ import annotations

from django.conf import settings


def on_knxt() -> bool:
    return getattr(settings, "COACH_PLATFORM", "standalone") == "knxt"
