"""Puts the coach backend on the path and starts Django, so the POC uses the coach's own users, prompts, interview
models, AI gateway and logging (console and ~/.aicoach/logs/coach-<date>.log). Settings also load ../.env, which is
where DEEPGRAM_API_KEY lives.

Every POC logger is named coach.deepgram_poc.*, so its lines land in the coach's handlers."""

from __future__ import annotations

import os
import sys
from pathlib import Path

POC_DIR = Path(__file__).resolve().parent
BACKEND = POC_DIR.parent / "backend"


def setup() -> None:
    if str(BACKEND) not in sys.path:
        sys.path.insert(0, str(BACKEND))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.local")
    import django

    django.setup()
