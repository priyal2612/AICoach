"""Session routes: create (Idempotency-Key header required), read, consents, start, pause, resume, cancel, and
documents (a resume or job description file -> its text, for the setup form)."""

from __future__ import annotations

from uuid import UUID

from rest_framework.request import Request
from rest_framework.response import Response

from ai_interview.api.schemas import ConsentsIn, CreateIn
from ai_interview.application import session_service
from ai_interview.domain.entities import CreateInterview, InterviewConfig
from ai_interview.models import InterviewSession
from ai_interview.repositories import session_for
from platform_core.api import ActorView, dump, parse
from platform_core.errors import ValidationFailed
from platform_core.host import resume_file
from platform_core.observability.tool_runs import ToolRunMixin
from platform_core.security.actor import user_id
from platform_core.storage import resumes

MAX_DOCUMENT_CHARS = 20000  # InterviewConfig.resume_text / jd_text


class SessionsView(ToolRunMixin, ActorView):
    """GET: your interviews, newest first. POST: create one (send an Idempotency-Key header)."""

    usage_module, actions = "ai_interview", {"post": "create"}

    def get(self, request: Request) -> Response:
        rows = InterviewSession.objects.filter(user_id=user_id(self.actor)).order_by("-created_at")[:50]
        return Response([dump(session_service.view(s)) for s in rows])

    def post(self, request: Request) -> Response:
        key = request.headers.get("Idempotency-Key", "").strip()
        if len(key) < 8:
            raise ValidationFailed("Send an Idempotency-Key header (8+ characters) to create an interview.")
        body = parse(CreateIn, request.data)
        out = session_service.create(self.actor, CreateInterview(config=body.config, consents=body.consents,
                                                                 idempotency_key=key, source=body.source,
                                                                 source_ref=body.source_ref))
        return Response(dump(out), status=201)


class PreviewView(ActorView):
    """POST an InterviewConfig: is it valid, what does it cost, which consents does it need? Creates nothing."""

    def post(self, request: Request) -> Response:
        return Response(dump(session_service.preview(self.actor, parse(InterviewConfig, request.data))))


class SessionView(ActorView):
    def get(self, request: Request, session_id: UUID) -> Response:
        return Response(dump(session_service.view(session_for(self.actor, session_id))))


class ConsentsView(ActorView):
    def post(self, request: Request, session_id: UUID) -> Response:
        body = parse(ConsentsIn, request.data)
        return Response(dump(session_service.record_consents(self.actor, session_id, list(body.granted))))


class StartView(ToolRunMixin, ActorView):
    usage_module, actions = "ai_interview", {"post": "start"}

    def post(self, request: Request, session_id: UUID) -> Response:
        return Response(dump(session_service.start(self.actor, session_id)))


class PauseView(ActorView):
    def post(self, request: Request, session_id: UUID) -> Response:
        return Response(dump(session_service.pause(self.actor, session_id)))


class ResumeView(ActorView):
    def post(self, request: Request, session_id: UUID) -> Response:
        return Response(dump(session_service.resume(self.actor, session_id)))


class EndView(ActorView):
    """The candidate ends the interview: a report if anything was answered, otherwise cancelled."""

    def post(self, request: Request, session_id: UUID) -> Response:
        return Response(dump(session_service.end(self.actor, session_id)))


class CancelView(ActorView):
    def post(self, request: Request, session_id: UUID) -> Response:
        return Response(dump(session_service.cancel(self.actor, session_id)))


class DocumentTextView(ActorView):
    """POST documents (multipart "file": PDF, DOCX or TXT; "kind": resume | jd) -> its text, for the setup form to
    put in the interview's resume_text / jd_text (the text is saved with the interview). A resume's original file is
    also kept in GCS (platform_core/storage/resumes.py), named after the optional "company" and "role" fields."""

    def post(self, request: Request) -> Response:
        upload, kind = request.FILES.get("file"), str(request.data.get("kind", "resume"))
        if upload is None or kind not in ("resume", "jd"):
            raise ValidationFailed("Send the file as multipart 'file' with kind 'resume' or 'jd'.")
        data = upload.read()
        try:
            text = resume_file.extract_text(upload.name, data)
        except resume_file.ResumeFileError as e:
            raise ValidationFailed(str(e)) from None
        text = text[:MAX_DOCUMENT_CHARS]
        stored = None
        if kind == "resume":
            stored = resumes.keep(user_id(self.actor), upload.name or "", data,
                                  company=str(request.data.get("company", "")), role=str(request.data.get("role", "")))
        return Response({"kind": kind, "name": upload.name, "text": text, "chars": len(text), "stored": stored})

