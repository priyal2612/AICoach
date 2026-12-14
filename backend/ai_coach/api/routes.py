"""REST API of the AI Coach under /api/v1/coach/: the chat, and each capability's own endpoint (the standalone pages
use the same capability services the chat graph uses)."""

from __future__ import annotations

from uuid import UUID

from django.http import HttpResponse
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from ai_coach import handlers
from ai_coach.api.schemas import DecisionIn, MessageIn, StepIn
from ai_coach.application import conversation_service
from ai_coach.capabilities.interview_qna import service as qna
from ai_coach.capabilities.interview_qna.schemas import QnaArgs
from ai_coach.capabilities.resume_builder import service as builder
from ai_coach.capabilities.resume_builder.export import to_docx
from ai_coach.capabilities.resume_builder.schemas import BuildArgs
from ai_coach.capabilities.resume_checker import service as checker
from ai_coach.capabilities.resume_checker.schemas import CheckArgs
from ai_coach.capabilities.roadmap import service as roadmaps
from ai_coach.capabilities.roadmap.schemas import RoadmapArgs
from ai_coach.integrations.interview_client import verify_webhook, webhook_secret
from ai_coach.models import Conversation, InterviewSummary, ResumeCheck, ResumeDraft, Roadmap, RoadmapStep
from platform_core.api import ActorView, dump, parse
from platform_core.host.context import get_snapshot
from platform_core.observability.tool_runs import ToolRunMixin
from platform_core.security.actor import user_id
from platform_core.security.authorization import owned


# ---- chat ---------------------------------------------------------------------------------------------------------
class ConversationsView(ActorView):
    def get(self, request: Request) -> Response:
        rows = Conversation.objects.filter(user_id=user_id(self.actor)).order_by("-updated_at")[:50]
        return Response([{"id": str(c.pk), "title": c.title, "updated_at": c.updated_at} for c in rows])

    def post(self, request: Request) -> Response:
        c = conversation_service.create(self.actor, str(request.data.get("title", "")))
        return Response({"id": str(c.pk), "title": c.title}, status=201)


class ConversationView(ActorView):
    def get(self, request: Request, conversation_id: UUID) -> Response:
        c = conversation_service.conversation_for(self.actor, conversation_id)
        pending = c.launches.filter(status="proposed").first()
        return Response({"id": str(c.pk), "title": c.title,
                         "awaiting_confirmation": str(pending.pk) if pending else None,
                         "messages": [{"id": str(m.pk), "role": m.role, "content": m.content, "cards": m.cards,
                                       "created_at": m.created_at} for m in c.messages.all()]})

    def delete(self, request: Request, conversation_id: UUID) -> Response:
        conversation_service.conversation_for(self.actor, conversation_id).delete()
        return Response(status=204)


class MessagesView(ToolRunMixin, ActorView):
    """POST {text}; send an Idempotency-Key header so a retried send returns the same reply."""

    usage_module, actions = "ai_coach", {"post": "message"}

    def post(self, request: Request, conversation_id: UUID) -> Response:
        body = parse(MessageIn, request.data)
        key = request.headers.get("Idempotency-Key", "").strip()[:120]
        return Response(dump(conversation_service.send(self.actor, conversation_id, body.text, key)))


class LaunchDecisionView(ToolRunMixin, ActorView):
    """POST {accept, consents}: confirm or decline an interview the Coach proposed."""

    usage_module, actions = "ai_coach", {"post": "launch_decision"}

    def post(self, request: Request, conversation_id: UUID, launch_id: UUID) -> Response:
        body = parse(DecisionIn, request.data)
        return Response(dump(conversation_service.decide_launch(self.actor, conversation_id, launch_id,
                                                                body.accept, list(body.consents))))


# ---- capabilities on their own ------------------------------------------------------------------------------------
class RoadmapsView(ToolRunMixin, ActorView):
    usage_module, actions = "ai_coach.roadmap", {"post": "create"}

    def get(self, request: Request) -> Response:
        rows = Roadmap.objects.filter(user_id=user_id(self.actor)).order_by("-created_at")[:20]
        return Response([roadmaps.roadmap_dict(r) for r in rows])

    def post(self, request: Request) -> Response:
        r = roadmaps.create(self.actor, parse(RoadmapArgs, request.data), get_snapshot(self.actor))
        return Response(roadmaps.roadmap_dict(r), status=201)


class RoadmapView(ActorView):
    def get(self, request: Request, roadmap_id: UUID) -> Response:
        return Response(roadmaps.roadmap_dict(owned(Roadmap.objects, self.actor, pk=roadmap_id)))


class RoadmapStepView(ActorView):
    def patch(self, request: Request, roadmap_id: UUID, step_id: UUID) -> Response:
        r = owned(Roadmap.objects, self.actor, pk=roadmap_id)
        step = RoadmapStep.objects.filter(roadmap=r, pk=step_id).first()
        if step is None:
            return Response(status=404)
        step.status = parse(StepIn, request.data).status
        step.save(update_fields=["status", "updated_at"])
        return Response(roadmaps.roadmap_dict(r))


class QnaQuestionsView(ToolRunMixin, ActorView):
    usage_module, actions = "ai_coach.interview_qna", {"post": "questions"}

    def post(self, request: Request) -> Response:
        args = parse(QnaArgs, request.data)
        return Response(dump(qna.questions(self.actor, args, get_snapshot(self.actor))))


class QnaFeedbackView(ToolRunMixin, ActorView):
    usage_module, actions = "ai_coach.interview_qna", {"post": "feedback"}

    def post(self, request: Request) -> Response:
        args = parse(QnaArgs, request.data)
        if not (args.question and args.answer):
            return Response({"code": "validation_failed", "detail": "Send question and answer."}, status=400)
        return Response(qna.feedback(self.actor, args))


class ResumeChecksView(ToolRunMixin, ActorView):
    usage_module, actions = "ai_coach.resume_checker", {"post": "check"}

    def get(self, request: Request) -> Response:
        rows = ResumeCheck.objects.filter(user_id=user_id(self.actor)).order_by("-created_at")[:20]
        return Response([checker.check_dict(r) for r in rows])

    def post(self, request: Request) -> Response:
        r = checker.check(self.actor, parse(CheckArgs, request.data), get_snapshot(self.actor))
        return Response(checker.check_dict(r), status=201)


class ResumeDraftsView(ToolRunMixin, ActorView):
    usage_module, actions = "ai_coach.resume_builder", {"post": "draft"}

    def get(self, request: Request) -> Response:
        rows = ResumeDraft.objects.filter(user_id=user_id(self.actor)).order_by("-created_at")[:20]
        return Response([builder.draft_dict(d) for d in rows])

    def post(self, request: Request) -> Response:
        d = builder.draft(self.actor, parse(BuildArgs, request.data), get_snapshot(self.actor))
        return Response(builder.draft_dict(d), status=201)


class ResumeDraftExportView(ActorView):
    def get(self, request: Request, draft_id: UUID) -> HttpResponse:
        d = owned(ResumeDraft.objects, self.actor, pk=draft_id)
        r = HttpResponse(to_docx(d.markdown),
                         content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        r["Content-Disposition"] = 'attachment; filename="resume.docx"'
        return r


class InterviewSummariesView(ActorView):
    def get(self, request: Request) -> Response:
        rows = InterviewSummary.objects.filter(user_id=user_id(self.actor)).order_by("-created_at")[:20]
        return Response([{"session_id": str(s.session_id), "role": s.role, "mode": s.assessment_mode,
                          "overall": s.overall, "strengths": s.strengths, "improvements": s.improvements,
                          "practice_topics": s.practice_topics, "created_at": s.created_at} for s in rows])


class InterviewWebhookView(APIView):
    """POST from the AI Interview service (interview.started / ended / completed / failed). No user sign-in: the
    X-AI-Interview-Signature header (HMAC of the raw body with AI_COACH_INTERVIEW_WEBHOOK_SECRET) is the proof."""

    authentication_classes: list = []
    permission_classes: list = []

    def post(self, request: Request) -> Response:
        raw = request.body
        try:
            event = verify_webhook(raw, request.headers.get("X-AI-Interview-Signature", ""), webhook_secret())
        except ValueError:
            return Response({"code": "bad_signature"}, status=401)
        handlers.on_interview_event(event)
        return Response(status=204)
