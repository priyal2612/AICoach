"""Development auth: the `X-User-Id` header carries a user's UUID or username. KonnectNXT uses its own JWT
authentication (the coach views declare none, so they take the project default).

The POC web app always sends GUEST; that user is created on first use with the pro allowance."""

from __future__ import annotations

import uuid
from typing import Any

from django.conf import settings
from django.contrib.auth import get_user_model
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed

GUEST = "guest"


def guest_user() -> Any:
    from standalone.models import Profile

    user, _ = get_user_model().objects.get_or_create(username=GUEST, defaults={"email": "guest@example.com"})
    Profile.objects.get_or_create(user=user, defaults={"plan": "pro", "headline": "Guest"})
    return user


class DevHeaderAuthentication(BaseAuthentication):
    def authenticate(self, request: Any) -> tuple[Any, None] | None:
        if not settings.DEV_AUTH:
            raise AuthenticationFailed("Dev auth is off; configure the platform's authentication.")
        ref = (request.headers.get("X-User-Id") or "").strip()
        if not ref:
            return None
        users = get_user_model().objects.filter(is_active=True)
        user: Any
        try:
            user = users.get(pk=uuid.UUID(ref))
        except ValueError:
            user = users.filter(username=ref).first()
        except get_user_model().DoesNotExist:
            user = None
        if user is None and ref == GUEST:
            user = guest_user()
        if user is None:
            raise AuthenticationFailed("Unknown user")
        return (user, None)

    def authenticate_header(self, request: Any) -> str:
        return "X-User-Id"
