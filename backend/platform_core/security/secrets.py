"""Provider credentials come from the server's environment (Secret Manager in production) and never reach the
browser: the browser gets short-lived, scoped tokens instead (a signed file link)."""

from __future__ import annotations

import os

from platform_core.errors import KnxtError


class SecretMissing(KnxtError):
    status, code, title = 503, "feature_unavailable", "This feature is not configured on the server"


def get(name: str, required: bool = True) -> str:
    value = os.environ.get(name, "")
    if required and not value:
        raise SecretMissing(f"{name} is not set on the server.")
    return value
