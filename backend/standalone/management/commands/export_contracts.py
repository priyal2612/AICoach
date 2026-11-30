"""Writes the typed contracts as JSON Schema: the API request/response models and the event payloads.

    uv run python manage.py export_contracts     -> ../contracts/openapi/schemas/*.json, ../contracts/events/*.json

The OpenAPI file (manage.py spectacular) lists the routes; these schemas are the bodies (the views use pydantic).
Re-run after changing a contract; CI compares them (a removed or renamed field is a breaking change).
"""

import json
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from pydantic import BaseModel

from ai_coach.api.schemas import DecisionIn, MessageIn
from ai_coach.domain.entities import CapabilityResult, ChatReply
from ai_interview.api.schemas import AnswerIn, CancelTurnIn, ConsentsIn, CreateIn, ProctoringBatchIn
from ai_interview.domain.entities import (
    CreateInterview,
    InterviewConfig,
    InterviewPreview,
    ReportSummary,
    ReportView,
    SessionView,
    TurnResult,
)

API: dict[str, type[BaseModel]] = {
    "interview.CreateIn": CreateIn, "interview.CreateInterview": CreateInterview, "interview.InterviewConfig": InterviewConfig,
    "interview.InterviewPreview": InterviewPreview, "interview.SessionView": SessionView, "interview.AnswerIn": AnswerIn,
    "interview.TurnResult": TurnResult, "interview.CancelTurnIn": CancelTurnIn, "interview.ConsentsIn": ConsentsIn,
    "interview.ReportView": ReportView, "interview.ReportSummary": ReportSummary,
    "interview.ProctoringBatchIn": ProctoringBatchIn, "coach.MessageIn": MessageIn, "coach.DecisionIn": DecisionIn,
    "coach.ChatReply": ChatReply, "coach.CapabilityResult": CapabilityResult,
}

INTERVIEW_COMPLETED = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "interview.completed",
    "description": "Published once per session (outbox key interview.completed:<session_id>) when its report is ready. "
                   "Ids and a minimal summary only; consumers fetch the authorised summary via ai_interview.public.",
    "type": "object",
    "required": ["event", "version", "session_id", "user_id", "assessment_mode", "purpose", "role", "source",
                 "source_ref", "overall", "completed_at"],
    "additionalProperties": False,
    "properties": {
        "event": {"const": "interview.completed"}, "version": {"const": 1},
        "session_id": {"type": "string", "format": "uuid"}, "user_id": {"type": "string", "format": "uuid"},
        "assessment_mode": {"enum": ["conversational", "mcq", "coding"]}, "purpose": {"enum": ["practice", "assessment"]},
        "role": {"type": "string"}, "source": {"enum": ["direct", "coach"]},
        "source_ref": {"type": "string", "description": "the caller's stable id, e.g. coach_conversation:<id>"},
        "overall": {"type": ["number", "null"]}, "completed_at": {"type": ["string", "null"], "format": "date-time"},
    },
}


class Command(BaseCommand):
    help = "Export the API and event contracts as JSON Schema."

    def handle(self, *args, **options):
        root = Path(settings.BASE_DIR).parent / "contracts"
        out = root / "openapi" / "schemas"
        out.mkdir(parents=True, exist_ok=True)
        for name, model in API.items():
            (out / f"{name}.json").write_text(json.dumps(model.model_json_schema(), indent=2) + "\n", encoding="utf-8")
        (root / "events").mkdir(parents=True, exist_ok=True)
        (root / "events" / "interview.completed.json").write_text(json.dumps(INTERVIEW_COMPLETED, indent=2) + "\n",
                                                                   encoding="utf-8")
        self.stdout.write(f"{len(API)} API schemas, 1 event schema")
