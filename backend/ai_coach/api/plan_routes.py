"""REST API of the plan modules under /api/v1/coach/: intake, the plan week by week, tasks, "make it lighter",
calendar, readiness, pay benchmarks, skill gaps, artifact outlines, outreach scripts and drills. The chat reaches
the same services through the graph; these endpoints are for the buttons on its cards and for any page (or host
module) that wants one piece without the chat."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from django.http import HttpResponse
from pydantic import BaseModel, Field
from rest_framework.request import Request
from rest_framework.response import Response

from ai_coach.application import conversation_service
from ai_coach.capabilities.artifacts import service as artifacts
from ai_coach.capabilities.artifacts import templates
from ai_coach.capabilities.artifacts.schemas import ArtifactArgs
from ai_coach.capabilities.drills import rubrics
from ai_coach.capabilities.drills import service as drills
from ai_coach.capabilities.drills.schemas import AnswerIn, DrillArgs
from ai_coach.capabilities.outreach import service as outreach
from ai_coach.capabilities.outreach.schemas import OutreachArgs
from ai_coach.capabilities.plan import intake
from ai_coach.capabilities.plan import service as plan
from ai_coach.capabilities.skill_gaps import service as skill_gaps
from ai_coach.capabilities.skill_gaps.schemas import GapsArgs
from ai_coach.models import DrillSession, Roadmap
from platform_core.api import ActorView, dump, parse
from platform_core.errors import ValidationFailed
from platform_core.host.context import get_snapshot
from platform_core.observability.tool_runs import ToolRunMixin
from platform_core.security.actor import user_id
from platform_core.security.authorization import owned


class TaskIn(BaseModel):
    status: Literal["todo", "done", "skipped"]
    note: str = Field(default="", max_length=300, description="e.g. a link to the proof")


class BlockIn(BaseModel):
    choice: int = Field(default=0, ge=0, le=5, description="which fallback micro-task to add")


class StartIn(BaseModel):
    week: int = Field(default=1, ge=1, le=60)


class LightenIn(BaseModel):
    option_id: str = Field(min_length=1, max_length=40)


class CalendarIn(BaseModel):
    weeks: list[int] | None = Field(default=None, max_length=60)


def _roadmap(view: ActorView, roadmap_id: UUID) -> Roadmap:
    return owned(Roadmap.objects, view.actor, pk=roadmap_id)


# ---- intake -------------------------------------------------------------------------------------------------------
class PreferencesView(ActorView):
    """GET the saved intake answers (null before the first plan); PUT {hours_band, readiness, days?, time_of_day?,
    timezone?}."""

    def get(self, request: Request) -> Response:
        return Response({"preferences": intake.as_dict(intake.get(self.actor)), "options": intake.OPTIONS})

    def put(self, request: Request) -> Response:
        return Response(intake.as_dict(intake.save(self.actor, parse(intake.IntakeIn, request.data))))


class IntakeAnswerView(ToolRunMixin, ActorView):
    """POST the intake chips in a conversation: saves the answers, builds the plan and posts it as the reply."""

    usage_module, actions = "ai_coach.roadmap", {"post": "intake"}

    def post(self, request: Request, conversation_id: UUID) -> Response:
        body = parse(intake.IntakeAnswerIn, request.data)
        return Response(dump(conversation_service.answer_intake(self.actor, conversation_id, body.goal,
                                                                 body.goal_type, body)))


# ---- the plan week by week ----------------------------------------------------------------------------------------
class WeekView(ActorView):
    def get(self, request: Request, roadmap_id: UUID, week: int) -> Response:
        return Response(plan.week(self.actor, _roadmap(self, roadmap_id), week))


class StartWeekView(ActorView):
    """POST {week}: "Start week 1" - the plan starts today and the week's focus sessions are scheduled."""

    def post(self, request: Request, roadmap_id: UUID) -> Response:
        body = parse(StartIn, request.data or {})
        return Response(plan.start_week(self.actor, _roadmap(self, roadmap_id), body.week))


class TaskView(ActorView):
    def patch(self, request: Request, roadmap_id: UUID, task_id: UUID) -> Response:
        body = parse(TaskIn, request.data)
        return Response(plan.set_task(self.actor, _roadmap(self, roadmap_id), str(task_id), body.status, body.note))


class TaskBlockedView(ActorView):
    """POST {choice}: the task can't happen (no crit partner, shadowing fell through) - a 20-30 minute solo
    stand-in goes into the same week. The response lists the other stand-ins to switch to."""

    def post(self, request: Request, roadmap_id: UUID, task_id: UUID) -> Response:
        body = parse(BlockIn, request.data or {})
        return Response(plan.block_task(self.actor, _roadmap(self, roadmap_id), str(task_id), body.choice))


class LightenView(ActorView):
    """GET the options (move missed work, swap in higher-leverage proof, a lighter pace) with what each changes;
    POST {option_id} applies one."""

    def get(self, request: Request, roadmap_id: UUID) -> Response:
        r = _roadmap(self, roadmap_id)
        return Response({"roadmap_id": str(r.pk), **plan.lighten_preview(self.actor, r)})

    def post(self, request: Request, roadmap_id: UUID) -> Response:
        body = parse(LightenIn, request.data)
        return Response(plan.lighten_apply(self.actor, _roadmap(self, roadmap_id), body.option_id))


class CalendarView(ActorView):
    """POST {weeks?}: split the plan into 45-60 minute focus sessions on the candidate's days."""

    def get(self, request: Request, roadmap_id: UUID) -> Response:
        r = _roadmap(self, roadmap_id)
        return Response([plan.block_dict(b) for b in r.blocks.all()])

    def post(self, request: Request, roadmap_id: UUID) -> Response:
        body = parse(CalendarIn, request.data or {})
        r = _roadmap(self, roadmap_id)
        blocks = plan.build_calendar(self.actor, r, body.weeks)
        return Response({"sessions": blocks, "count": len(blocks),
                         "ics_url": f"/api/v1/coach/roadmaps/{r.pk}/calendar.ics"}, status=201)


class CalendarFileView(ActorView):
    """The plan's sessions as an .ics file for Google Calendar, Outlook or Apple Calendar."""

    def get(self, request: Request, roadmap_id: UUID) -> HttpResponse:
        r = _roadmap(self, roadmap_id)
        response = HttpResponse(plan.ics(self.actor, r), content_type="text/calendar; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="coach-plan.ics"'
        return response


class ReadinessView(ActorView):
    def get(self, request: Request, roadmap_id: UUID) -> Response:
        return Response(plan.readiness_preview(self.actor, _roadmap(self, roadmap_id), get_snapshot(self.actor)))


class RoadmapBenchmarksView(ActorView):
    def get(self, request: Request, roadmap_id: UUID) -> Response:
        r = _roadmap(self, roadmap_id)
        return Response(plan.benchmarks(self.actor, r, r.goal, get_snapshot(self.actor)))


class BenchmarksView(ActorView):
    """GET ?role=: pay bands and what postings expect, without a plan."""

    def get(self, request: Request) -> Response:
        role = request.query_params.get("role", "").strip()[:120]
        if len(role) < 2:
            raise ValidationFailed("Send ?role=")
        return Response(plan.benchmarks(self.actor, None, role, get_snapshot(self.actor)))


# ---- the plan's helpers -------------------------------------------------------------------------------------------
class SkillGapsView(ToolRunMixin, ActorView):
    usage_module, actions = "ai_coach.skill_gaps", {"post": "analyse"}

    def post(self, request: Request) -> Response:
        return Response(skill_gaps.analyse(self.actor, parse(GapsArgs, request.data), get_snapshot(self.actor)))


class ArtifactTemplatesView(ActorView):
    def get(self, request: Request) -> Response:
        return Response(templates.kinds())


class ArtifactsView(ToolRunMixin, ActorView):
    """POST {kind, role?, context?}: the template's outline and checklist, tailored to the candidate."""

    usage_module, actions = "ai_coach.artifact", {"post": "outline"}

    def post(self, request: Request) -> Response:
        doc = artifacts.outline(self.actor, parse(ArtifactArgs, request.data), get_snapshot(self.actor))
        if doc["kind"]:
            doc["markdown"] = artifacts.markdown(doc)
        return Response(doc)


class OutreachView(ToolRunMixin, ActorView):
    """POST {purpose, company?, role?, recipient?, channels?, context?}: ready-to-send messages and a follow-up."""

    usage_module, actions = "ai_coach.outreach", {"post": "write"}

    def post(self, request: Request) -> Response:
        return Response(outreach.write(self.actor, parse(OutreachArgs, request.data), get_snapshot(self.actor)))


class DrillsView(ToolRunMixin, ActorView):
    usage_module, actions = "ai_coach.drill", {"post": "start"}

    def get(self, request: Request) -> Response:
        rows = DrillSession.objects.filter(user_id=user_id(self.actor)).order_by("-created_at")[:20]
        return Response({"kinds": rubrics.kinds(), "drills": [drills.drill_dict(d) for d in rows]})

    def post(self, request: Request) -> Response:
        d = drills.start(self.actor, parse(DrillArgs, request.data), get_snapshot(self.actor))
        return Response(drills.drill_dict(d), status=201)


class DrillView(ActorView):
    def get(self, request: Request, drill_id: UUID) -> Response:
        return Response(drills.drill_dict(owned(DrillSession.objects, self.actor, pk=drill_id)))


class DrillAnswerView(ToolRunMixin, ActorView):
    """POST {answer}: structured feedback on this turn (scores with quotes, what went well, what to improve, a
    stronger response) and the counterpart's next line, until the drill is done."""

    usage_module, actions = "ai_coach.drill", {"post": "answer"}

    def post(self, request: Request, drill_id: UUID) -> Response:
        d = owned(DrillSession.objects, self.actor, pk=drill_id)
        body = parse(AnswerIn, request.data)
        return Response(drills.drill_dict(drills.answer(self.actor, d, body.answer)))
