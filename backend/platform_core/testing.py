"""Test helpers both apps use: a test case with the demo data seeded and an API client signed in as asha, and a way
to make one AI task answer a fixed output. Tests run on the offline fake provider; pytest-socket blocks the network."""

from __future__ import annotations

import io
import wave
from typing import Any
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from rest_framework.test import APIClient

from platform_core.llm import gateway as ai
from platform_core.security.actor import ActorRef

REAL_GENERATE = ai.generate


def replace_task(task: str, output: Any) -> Any:
    """Patch ai.generate so `task` answers `output` and every other task runs as usual."""
    def generate(actor: Any, name: str, input: Any, output_model: Any) -> Any:
        return output if name == task else REAL_GENERATE(actor, name, input, output_model)
    return mock.patch("platform_core.llm.gateway.generate", side_effect=generate)


class ApiTestCase(TestCase):
    BASE = "/api/v1/"

    def setUp(self) -> None:
        call_command("seed_demo", stdout=io.StringIO())
        users = get_user_model().objects
        self.asha, self.ravi = users.get(username="asha"), users.get(username="ravi")
        self.c = self.client_for(self.asha)

    @staticmethod
    def client_for(user: Any) -> APIClient:
        c = APIClient()
        c.credentials(HTTP_X_USER_ID=str(user.pk))
        return c

    def actor(self, user: Any = None) -> ActorRef:
        return ActorRef.user((user or self.asha).pk)

    def post(self, path: str, data: Any = None, **kw: Any) -> Any:
        return self.c.post(self.BASE + path, data or {}, format="json", **kw)

    def get(self, path: str, **kw: Any) -> Any:
        return self.c.get(self.BASE + path, **kw)


def wav(seconds: float, rate: int = 16000) -> bytes:
    """A silent mono 16-bit WAV of the given length (a spoken answer, for the speech tests)."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\0\0" * int(rate * seconds))
    return buf.getvalue()
