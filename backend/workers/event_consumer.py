"""Delivers outbox events (platform_core/messaging/events.py) in a loop, for deployments where events are not
delivered on commit (OUTBOX_DISPATCH=worker) and to retry ones whose handler failed.

    uv run python -m workers.event_consumer          (DJANGO_SETTINGS_MODULE=config.settings.local)
"""

from __future__ import annotations

import logging
import os
import time

log = logging.getLogger("workers")


def main(poll_s: float = 1.0) -> None:
    import django

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.local")
    django.setup()
    from django.db import close_old_connections

    from platform_core.messaging.events import dispatch_pending

    log.info("event consumer started")
    while True:
        try:
            if not dispatch_pending():
                time.sleep(poll_s)
        except Exception:
            log.exception("event dispatch failed")
            time.sleep(poll_s * 5)
        finally:
            close_old_connections()


if __name__ == "__main__":
    main()
