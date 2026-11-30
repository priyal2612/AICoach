"""Starting an AI Interview from the Coach - always explicit and confirmed:

1. propose(): build a configuration from the router's args and the profile (only LAUNCH_FIELDS; anything else is
   AI Interview's default), ask AI Interview what it would take (preview: valid?, credits, consents) and store an
   InterviewLaunch. Nothing is created or charged yet; the candidate sees a confirmation card.
2. confirm(): on the candidate's yes - with the consents they ticked - create the session through the interview
   client (idempotent per launch, so a double click creates one session). The candidate then continues in the
   standalone Interview UI. On no, the launch is declined.
"""

from __future__ import annotations

from typing import Any

from ai_coach.domain.entities import CapabilityResult, Card
from ai_coach.domain.policies import LAUNCH_FIELDS
from ai_coach.integrations.interview_client import InterviewConfig, client
from ai_coach.models import Conversation, InterviewLaunch, Message
from platform_core.errors import Conflict, KnxtError, NotFound, ValidationFailed
from platform_core.security.actor import ActorRef, user_id

CONSENT_TEXT = {
    "ai_processing": "My answers are evaluated by AI to give me feedback and a report.",
    "recording": "The interview's audio/video is recorded and kept for the retention period, then deleted.",
    "proctoring": "Browser signals (tab switches, camera off) are logged for human review; they are not a verdict.",
}


def _config(args: dict[str, Any], profile: dict[str, Any]) -> InterviewConfig:
    fields = {k: v for k, v in args.items() if k in LAUNCH_FIELDS and v not in (None, "")}
    fields.setdefault("role", profile.get("target_role") or profile.get("current_role") or "")
    if isinstance(fields.get("topics"), str):
        fields["topics"] = [t.strip() for t in fields["topics"].split(",") if t.strip()]
    return InterviewConfig.model_validate(fields)


def card_data(launch: InterviewLaunch) -> dict[str, Any]:
    return {"launch_id": str(launch.pk), "status": launch.status, "config": launch.config, "credits": launch.credits,
            "required_consents": [{"kind": k, "text": CONSENT_TEXT.get(k, k)} for k in launch.required_consents],
            "session_id": str(launch.session_id) if launch.session_id else None,
            "url": client().url(launch.session_id) if launch.session_id else None}


def propose(actor: ActorRef, conversation: Conversation, message: Message, args: dict[str, Any],
            profile: dict[str, Any], thread_id: str) -> CapabilityResult:
    try:
        config = _config(args, profile)
    except ValueError:
        return CapabilityResult(capability="interview_launch", status="needs_info",
                                text="Which role should the interview be for?")
    preview = client().preview(actor, config)
    if not preview.available:
        return CapabilityResult(capability="interview_launch", status="error",
                                text=f"I can't set up that interview: {preview.problem}")
    InterviewLaunch.objects.filter(conversation=conversation, status=InterviewLaunch.Status.PROPOSED).update(
        status=InterviewLaunch.Status.DECLINED, error="superseded by a newer proposal")
    launch = InterviewLaunch.objects.create(
        conversation=conversation, message=message, config=preview.config.model_dump(mode="json"),
        credits=preview.credits, required_consents=preview.required_consents, thread_id=thread_id)
    c = preview.config
    text = (f"I can set up a **{c.purpose} {c.assessment_mode}** interview for **{c.role}** "
            f"({c.interaction_channel}, {c.question_limit} questions). It uses {preview.credits} interview "
            f"credit{'s' if preview.credits != 1 else ''}. Please confirm below.")
    return CapabilityResult(capability="interview_launch", status="awaiting_confirmation", text=text,
                            cards=[Card(type="interview_confirmation", data=card_data(launch))],
                            data={"launch_id": str(launch.pk)})


def confirm(actor: ActorRef, launch_id: str, accept: bool, consents: list[str]) -> CapabilityResult:
    launch = InterviewLaunch.objects.filter(pk=launch_id, conversation__user_id=user_id(actor)).first()
    if launch is None:
        raise NotFound()
    if launch.status == InterviewLaunch.Status.LAUNCHED:  # a repeated confirmation: the same session
        return _launched(launch)
    if launch.status != InterviewLaunch.Status.PROPOSED:
        raise Conflict("This interview proposal is no longer open.")
    if not accept:
        launch.status = InterviewLaunch.Status.DECLINED
        launch.save(update_fields=["status", "updated_at"])
        return CapabilityResult(capability="interview_launch", text="No problem - I haven't set anything up.")
    missing = set(launch.required_consents) - set(consents)
    if missing:
        raise ValidationFailed(f"Please agree to: {', '.join(sorted(missing))}.")
    try:
        session = client().create(actor, InterviewConfig.model_validate(launch.config), consents=sorted(consents),
                                  idempotency_key=f"coach-launch-{launch.pk}",
                                  source_ref=f"coach_conversation:{launch.conversation_id}")
    except KnxtError as e:
        launch.status, launch.error = InterviewLaunch.Status.FAILED, e.detail[:200]
        launch.save(update_fields=["status", "error", "updated_at"])
        return CapabilityResult(capability="interview_launch", status="error",
                                text=f"I couldn't create the interview: {e.detail}")
    launch.status, launch.session_id = InterviewLaunch.Status.LAUNCHED, session.id
    launch.save(update_fields=["status", "session_id", "updated_at"])
    return _launched(launch)


def _launched(launch: InterviewLaunch) -> CapabilityResult:
    return CapabilityResult(capability="interview_launch",
                            text="Your interview is ready. Open it when you're set - it runs in AI Interview, and "
                                 "I'll bring the summary back here when you finish.",
                            cards=[Card(type="interview_launched", data=card_data(launch))],
                            data={"session_id": str(launch.session_id)})
