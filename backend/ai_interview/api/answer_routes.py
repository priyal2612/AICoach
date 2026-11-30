"""Answer routes: typed answers and MCQ choices (spoken answers come through voice_routes and the same use case),
and turns/<id>/cancel, which the page calls when the candidate talks over a question they weren't ready for."""

from __future__ import annotations

from uuid import UUID

from rest_framework.request import Request
from rest_framework.response import Response

from ai_interview.api.schemas import AnswerIn, CancelTurnIn
from ai_interview.application import answer_service
from platform_core.api import ActorView, dump, parse
from platform_core.errors import ValidationFailed
from platform_core.observability.tool_runs import ToolRunMixin


class AnswersView(ToolRunMixin, ActorView):
    """POST {turn_id, text | option} with an Idempotency-Key header."""

    usage_module, actions = "ai_interview", {"post": "answer"}

    def post(self, request: Request, session_id: UUID) -> Response:
        key = request.headers.get("Idempotency-Key", "").strip()
        if len(key) < 8:
            raise ValidationFailed("Send an Idempotency-Key header (8+ characters) with each answer.")
        body = parse(AnswerIn, request.data)
        out = answer_service.submit_answer(self.actor, session_id, body.turn_id, key=key, text=body.text,
                                           option=body.option)
        return Response(dump(out))


class CancelTurnView(ActorView):
    def post(self, request: Request, session_id: UUID, turn_id: UUID) -> Response:
        body = parse(CancelTurnIn, request.data or {})
        return Response(dump(answer_service.cancel_turn(self.actor, session_id, turn_id, body.reason)))
