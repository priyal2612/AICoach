"""The report of an interview: pending while it is generated in the background, then ready (or failed)."""

from __future__ import annotations

from uuid import UUID

from rest_framework.request import Request
from rest_framework.response import Response

from ai_interview.application import report_service
from platform_core.api import ActorView, dump


class ReportView(ActorView):
    def get(self, request: Request, session_id: UUID) -> Response:
        return Response(dump(report_service.get(self.actor, session_id)))


class SummaryView(ActorView):
    """The limited summary other modules may read (null until the report is ready)."""

    def get(self, request: Request, session_id: UUID) -> Response:
        out = report_service.summary(self.actor, session_id)
        return Response(dump(out) if out else None)
