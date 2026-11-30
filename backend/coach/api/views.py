"""REST API under /api/v1/coach/ (LLD section 9). A candidate only ever sees their own rows (others' are 404).

Errors are knxt problem+json (`code`): validation_failed 400, not_found 404, conflict 409, entitlement_exceeded 402,
ai_* (422 / 502 / 503). Authentication is the project default (JWT in KonnectNXT, the dev header standalone).
"""

from __future__ import annotations

import datetime as dt
import json
import re
from typing import Any, Literal
from uuid import UUID

from django.db.models import Manager, Model, QuerySet
from django.http import HttpResponse, StreamingHttpResponse
from pydantic import BaseModel, Field, ValidationError
from rest_framework.renderers import BaseRenderer, JSONRenderer
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from coach import serializers as ser
from coach import speech
from coach.models import Attempt, FitCheck, Interview, Memory, Message, ResumeReview, Roadmap, Session
from coach.platform.actor import ActorRef, actor_from_request, user_id
from coach.platform.core import NotFound, ValidationFailed
from coach.services import chat, fit, practice, resume
from coach.services import interview as iv_svc
from coach.services import roadmap as rm_svc

Level = Literal["beginner", "intermediate", "advanced"]


def parse[T: BaseModel](model: type[T], data: Any) -> T:
    try:
        return model.model_validate(data)
    except ValidationError as e:
        raise ValidationFailed("One or more fields are invalid.",
                               errors=json.loads(e.json(include_url=False, include_input=False))) from None


def owned[M: Model](qs: Manager[M] | QuerySet[M], actor: ActorRef, **kw: Any) -> M:
    obj = qs.filter(user_id=user_id(actor), **kw).first()
    if obj is None:
        raise NotFound()
    return obj


class CoachView(APIView):
    @property
    def actor(self) -> ActorRef:
        return actor_from_request(self.request)


# ---- request models --------------------------------------------------------
class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    feature: Literal["roadmap", "practice", "interview", "fit", "resume", "guidance"] | None = None
    job_id: UUID | None = None


class RoadmapIn(BaseModel):
    topic: str = Field(min_length=1, max_length=120)
    level: Level | None = None
    hours_per_week: int | None = Field(default=None, ge=1, le=80)
    deadline: dt.date | None = None
    target_role: str = ""


class StepIn(BaseModel):
    status: Literal["todo", "in_progress", "done", "skipped"]


class SetIn(BaseModel):
    topic: str = Field(min_length=1)
    difficulty: Level = "beginner"
    n: int = Field(default=5, ge=1, le=10)


class AttemptIn(BaseModel):
    question_id: UUID
    answer: str = Field(min_length=1, max_length=5000)


class InterviewIn(BaseModel):
    role: str = Field(min_length=1, max_length=120)
    seniority: Literal["junior", "mid", "senior"] = "mid"
    interview_type: Literal["technical", "hr", "behavioral", "mixed"] = "mixed"
    num_questions: int = Field(default=5, ge=1, le=15)
    jd_text: str = Field(default="", max_length=20000)
    coach_mode: bool = False


class AnswerIn(BaseModel):
    answer: str = Field(min_length=1, max_length=5000)


class FitIn(BaseModel):
    jd_text: str = Field(default="", max_length=20000)
    job_id: UUID | None = None


class ResumeIn(BaseModel):
    resume_text: str = Field(default="", max_length=60000)
    jd_text: str = Field(default="", max_length=20000)
    job_ref: str = ""


class RatingIn(BaseModel):
    rating: Literal[1, -1]


class TtsIn(BaseModel):
    text: str = Field(min_length=1, max_length=5000)


# ---- sessions & chat ------------------------------------------------------
class SessionsView(CoachView):
    def get(self, request: Request) -> Response:
        rows = Session.objects.filter(user_id=user_id(self.actor)).order_by("-updated_at")
        return Response([ser.session(s) for s in rows])

    def post(self, request: Request) -> Response:
        return Response(ser.session(Session.objects.create(user_id=user_id(self.actor))), status=201)


class SessionDetailView(CoachView):
    def get(self, request: Request, session_id: UUID) -> Response:
        s = owned(Session.objects, self.actor, pk=session_id)
        return Response({**ser.session(s), "summary": s.summary,
                         "messages": [ser.message(m) for m in s.messages.order_by("created_at", "id")]})

    def delete(self, request: Request, session_id: UUID) -> Response:
        owned(Session.objects, self.actor, pk=session_id).delete()  # messages go with it
        return Response(status=204)


def _sse(event: str, data: Any) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


class EventStreamRenderer(BaseRenderer):
    media_type = "text/event-stream"
    format = "sse"

    def render(self, data: Any, accepted_media_type: str | None = None, renderer_context: Any = None) -> bytes:
        return json.dumps(data, default=str).encode()  # only reached for error responses


class MessagesView(CoachView):
    renderer_classes = [JSONRenderer, EventStreamRenderer]

    def post(self, request: Request, session_id: UUID) -> Response | StreamingHttpResponse:
        s = owned(Session.objects, self.actor, pk=session_id)
        body = parse(MessageIn, request.data)
        # Computed first so quota and AI errors return their real status (402 / 503), then streamed.
        turn = chat.handle(self.actor, s, body.text, body.feature, str(body.job_id) if body.job_id else None)
        payload = {"message_id": turn.message_id, "feature": turn.feature, "text": turn.text, "cards": turn.cards,
                   "chips": turn.chips, "tools": turn.tool_events, "quota": turn.quota, "trace": turn.trace,
                   "understood": turn.understood}
        if "text/event-stream" not in request.headers.get("Accept", ""):
            return Response(payload)

        def gen() -> Any:
            for t in turn.tool_events:
                yield _sse("tool", t)
            words = re.findall(r"\S+\s*", turn.text)
            for i in range(0, len(words), 3):
                yield _sse("token", {"text": "".join(words[i:i + 3])})
            for c in turn.cards:
                yield _sse("card", c)
            yield _sse("done", {"message_id": turn.message_id, "feature": turn.feature, "chips": turn.chips,
                                "quota": turn.quota, "trace": turn.trace, "understood": turn.understood})

        r = StreamingHttpResponse(gen(), content_type="text/event-stream")
        r["Cache-Control"] = "no-cache"
        r["X-Accel-Buffering"] = "no"
        return r


class RatingView(CoachView):
    def post(self, request: Request, message_id: UUID) -> Response:
        m = Message.objects.filter(pk=message_id, session__user_id=user_id(self.actor)).first()
        if not m:
            raise NotFound()
        m.rating = parse(RatingIn, request.data).rating
        m.save(update_fields=["rating", "updated_at"])
        return Response({"ok": True})


# ---- F1 / F4 roadmaps ------------------------------------------------------
class RoadmapsView(CoachView):
    def get(self, request: Request) -> Response:
        rows = Roadmap.objects.filter(user_id=user_id(self.actor)).order_by("-created_at")
        return Response([ser.roadmap(r) for r in rows])

    def post(self, request: Request) -> Response:
        b = parse(RoadmapIn, request.data)
        rm = rm_svc.create(self.actor, b.topic, b.level, b.hours_per_week, b.deadline, b.target_role)
        return Response(ser.roadmap(rm), status=201)


class RoadmapDetailView(CoachView):
    def get(self, request: Request, roadmap_id: UUID) -> Response:
        return Response(ser.roadmap(owned(Roadmap.objects, self.actor, pk=roadmap_id)))


class StepView(CoachView):
    def patch(self, request: Request, roadmap_id: UUID, step_id: UUID) -> Response:
        owned(Roadmap.objects, self.actor, pk=roadmap_id)
        st = rm_svc.set_step_status(self.actor, step_id, parse(StepIn, request.data).status)
        if not st or st.roadmap_id != roadmap_id:
            raise NotFound()
        return Response(ser.step(st))


# ---- F2 practice ----------------------------------------------------------
class PracticeSetView(CoachView):
    def post(self, request: Request) -> Response:
        b = parse(SetIn, request.data)
        qs = practice.get_set(self.actor, b.topic, b.difficulty, b.n)
        return Response({"topic": b.topic, "questions": [ser.question(q) for q in qs]}, status=201)


class AttemptView(CoachView):
    def post(self, request: Request) -> Response:
        b = parse(AttemptIn, request.data)
        a = practice.attempt(self.actor, b.question_id, b.answer)
        if not a:
            raise NotFound()
        return Response(ser.attempt(a), status=201)

    def get(self, request: Request) -> Response:
        qs = Attempt.objects.filter(user_id=user_id(self.actor)).select_related("question").order_by("-created_at")[:50]
        return Response([{**ser.attempt(a), "topic": a.question.topic, "created_at": a.created_at} for a in qs])


# ---- F3 interviews ---------------------------------------------------------
class InterviewsView(CoachView):
    def get(self, request: Request) -> Response:
        rows = Interview.objects.filter(user_id=user_id(self.actor)).order_by("-created_at")
        return Response([ser.interview(i, False) for i in rows])

    def post(self, request: Request) -> Response:
        b = parse(InterviewIn, request.data)
        iv = iv_svc.start(self.actor, b.role, b.seniority, b.interview_type, b.num_questions, b.jd_text, b.coach_mode)
        return Response(ser.interview(iv), status=201)


class InterviewDetailView(CoachView):
    def get(self, request: Request, interview_id: UUID) -> Response:
        iv = iv_svc.expire_if_stale(owned(Interview.objects, self.actor, pk=interview_id))
        return Response(ser.interview(iv))


class InterviewAnswerView(CoachView):
    def post(self, request: Request, interview_id: UUID) -> Response:
        iv = owned(Interview.objects, self.actor, pk=interview_id)
        res = iv_svc.answer(self.actor, iv, parse(AnswerIn, request.data).answer)
        if res["done"]:
            iv_svc.finish(self.actor, iv)
            res["scorecard"] = iv.scorecard_json
        return Response(res)


class InterviewFinishView(CoachView):
    def post(self, request: Request, interview_id: UUID) -> Response:
        iv = owned(Interview.objects, self.actor, pk=interview_id)
        return Response(ser.interview(iv_svc.finish(self.actor, iv)))


# ---- F5 fit ---------------------------------------------------------------
class FitChecksView(CoachView):
    def get(self, request: Request) -> Response:
        rows = FitCheck.objects.filter(user_id=user_id(self.actor)).order_by("-created_at")
        return Response([ser.fit(f) for f in rows])

    def post(self, request: Request) -> Response:
        b = parse(FitIn, request.data)
        if not b.jd_text.strip() and not b.job_id:
            raise ValidationFailed("Provide jd_text or job_id.")
        fc = fit.check(self.actor, b.jd_text, str(b.job_id) if b.job_id else None)
        if not fc:
            raise NotFound("Job not found.")
        return Response(ser.fit(fc), status=201)


# ---- F6 resume review ------------------------------------------------------
class ResumeReviewsView(CoachView):
    def get(self, request: Request) -> Response:
        rows = ResumeReview.objects.filter(user_id=user_id(self.actor)).order_by("-created_at")
        return Response([ser.review(r) for r in rows])

    def post(self, request: Request) -> Response:
        b = parse(ResumeIn, request.data)
        rv = resume.create(self.actor, b.resume_text, b.jd_text, b.job_ref)
        if rv is None:
            raise ValidationFailed("Resume text is missing or too short (save it in your profile or send resume_text).")
        return Response({"task_id": str(rv.pk), **ser.review(rv)}, status=202)


class ResumeReviewDetailView(CoachView):
    def get(self, request: Request, review_id: UUID) -> Response:
        return Response(ser.review(owned(ResumeReview.objects, self.actor, pk=review_id)))


# ---- memory ---------------------------------------------------------------
class MemoryView(CoachView):
    def get(self, request: Request) -> Response:
        rows = Memory.objects.filter(user_id=user_id(self.actor)).order_by("-created_at")
        return Response([ser.memory(m) for m in rows])


class MemoryDetailView(CoachView):
    def delete(self, request: Request, memory_id: UUID) -> Response:
        owned(Memory.objects, self.actor, pk=memory_id).delete()
        return Response(status=204)


class MemoryConfirmView(CoachView):
    def post(self, request: Request, memory_id: UUID) -> Response:
        m = owned(Memory.objects, self.actor, pk=memory_id)
        m.confirmed = True
        m.save(update_fields=["confirmed", "updated_at"])
        return Response(ser.memory(m))


# ---- speech (voice mock interview) ----------------------------------------
class TranscribeView(CoachView):
    """Speech-to-text for a spoken answer (multipart field "audio", a WAV). Returns {text, language}."""

    def post(self, request: Request) -> Response:
        f = request.FILES.get("audio")
        if not f:
            raise ValidationFailed("Send the recording as multipart field 'audio'.")
        return Response(speech.transcribe(self.actor, f.read()))


class TtsView(CoachView):
    """Text-to-speech for interview questions: audio/wav, or 204 when no speech engine is available."""

    def post(self, request: Request) -> HttpResponse | Response:
        wav = speech.speak(self.actor, parse(TtsIn, request.data).text.strip())
        return HttpResponse(wav, content_type="audio/wav") if wav else Response(status=204)
