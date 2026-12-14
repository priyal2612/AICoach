"""What every API view shares: pydantic request parsing (problem+json on failure), the signed-in actor, and
newline-delimited JSON streaming for long-running responses."""

from __future__ import annotations

import json
from typing import Any

from django.http import StreamingHttpResponse
from pydantic import BaseModel, ValidationError
from rest_framework.renderers import BaseRenderer
from rest_framework.views import APIView

from platform_core.errors import ValidationFailed
from platform_core.security.actor import ActorRef, actor_from_request


def parse[T: BaseModel](model: type[T], data: Any) -> T:
    try:
        return model.model_validate(data)
    except ValidationError as e:
        raise ValidationFailed("One or more fields are invalid.",
                               errors=json.loads(e.json(include_url=False, include_input=False))) from None


def dump(model: BaseModel | list[BaseModel]) -> Any:
    if isinstance(model, list):
        return [m.model_dump(mode="json") for m in model]
    return model.model_dump(mode="json")


class ActorView(APIView):
    @property
    def actor(self) -> ActorRef:
        """The signed-in user; or, for a service's own sign-ins (an API key acting for someone, a candidate token),
        the ActorRef that sign-in put on request.auth."""
        acting = getattr(self.request.auth, "actor", None)
        return acting if acting is not None else actor_from_request(self.request)


class NdjsonRenderer(BaseRenderer):
    media_type = "application/x-ndjson"
    format = "ndjson"

    def render(self, data: Any, accepted_media_type: str | None = None, renderer_context: Any = None) -> bytes:
        return json.dumps(data, default=str).encode()  # only reached for error responses


def ndjson(stream: Any) -> StreamingHttpResponse:
    r = StreamingHttpResponse(stream, content_type="application/x-ndjson")
    r["Cache-Control"] = "no-cache"
    r["X-Accel-Buffering"] = "no"
    return r
