"""knxt.core: UUIDv7 keys, BaseModel and the typed errors the API renders as problem+json."""

from __future__ import annotations

from typing import TYPE_CHECKING

from coach.platform import on_knxt

if TYPE_CHECKING or not on_knxt():
    from standalone.core.errors import (
        Conflict,
        EntitlementExceeded,
        KnxtError,
        NotFound,
        PermissionDenied,
        ValidationFailed,
    )
    from standalone.core.fields import UUIDv7Field
    from standalone.core.models import BaseModel
else:
    from knxt.core.errors import (
        Conflict,
        EntitlementExceeded,
        KnxtError,
        NotFound,
        PermissionDenied,
        ValidationFailed,
    )
    from knxt.core.fields import UUIDv7Field
    from knxt.core.models import BaseModel

__all__ = ["BaseModel", "Conflict", "EntitlementExceeded", "KnxtError", "NotFound", "PermissionDenied", "UUIDv7Field",
           "ValidationFailed"]
