"""Proctoring routes: the candidate's browser sends signals; the candidate sees their flags; staff review them."""

from __future__ import annotations

from uuid import UUID

from django.http import HttpResponse
from rest_framework.request import Request
from rest_framework.response import Response

from ai_interview.api.schemas import ProctoringBatchIn, ReviewIn
from ai_interview.proctoring import event_ingestion, review_service
from platform_core.api import ActorView, parse
from platform_core.errors import PermissionDenied


def _reviewer(request: Request) -> None:
    if not getattr(request.user, "is_staff", False):  # knxt: OrgCapabilityPermission("interview.review")
        raise PermissionDenied("Only reviewers can see the review queue.")


class ProctoringEventsView(ActorView):
    def get(self, request: Request, session_id: UUID) -> Response:
        return Response(review_service.for_candidate(self.actor, session_id))

    def post(self, request: Request, session_id: UUID) -> Response:
        body = parse(ProctoringBatchIn, request.data)
        return Response(event_ingestion.ingest(self.actor, session_id, [e.model_dump() for e in body.events]))


class ReviewQueueView(ActorView):
    def get(self, request: Request) -> Response:
        _reviewer(request)
        return Response(review_service.queue(self.actor))


class ReviewSessionsView(ActorView):
    def get(self, request: Request) -> Response:
        _reviewer(request)
        return Response(review_service.proctored_sessions(self.actor))


class RecruiterReportView(ActorView):
    """The proctoring report PDF for one interview (recruiters/reviewers only)."""

    def get(self, request: Request, session_id: UUID) -> HttpResponse:
        _reviewer(request)
        pdf, name = review_service.recruiter_pdf(self.actor, session_id)
        res = HttpResponse(pdf, content_type="application/pdf")
        res["Content-Disposition"] = f'attachment; filename="{name}"'
        res["Cache-Control"] = "no-store"
        return res


class ReviewFlagView(ActorView):
    def post(self, request: Request, flag_id: UUID) -> Response:
        _reviewer(request)
        body = parse(ReviewIn, request.data)
        return Response(review_service.review(self.actor, flag_id, body.decision, body.note))
