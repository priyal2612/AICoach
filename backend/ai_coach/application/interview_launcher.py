"""Starting an AI Interview from the Coach - always explicit and confirmed. The interview itself runs in the separate
AI Interview service (the AiInterview project); the Coach only asks it for one and hands over the join link.

1. propose(): build an interview request from the router's args and the profile (only LAUNCH_FIELDS; anything else
   is the service's default) and store an InterviewLaunch. Nothing is created yet; the candidate sees a
   confirmation card.
2. confirm(): on the candidate's yes, create the interview through the interview client (once per launch, so a
   double click gives the same link) and show the join link. On no, the launch is declined. Consent to recording and
   proctoring is asked on the interview page itself.
"""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from ai_coach.domain.entities import CapabilityResult, Card
from ai_coach.domain.policies import LAUNCH_FIELDS
from ai_coach.integrations.interview_client import InterviewRequest, client
from ai_coach.models import Conversation, InterviewLaunch, Message
from platform_core.errors import Conflict, KnxtError, NotFound
from platform_core.security.actor import ActorRef, user_id


def _level(years: float) -> str:
    return "fresher" if years < 1 else "junior" if years < 3 else "mid-level" if years < 7 else "senior"


def _request(args: dict[str, Any], profile: dict[str, Any]) -> InterviewRequest:
    fields = {k: v for k, v in args.items() if k in LAUNCH_FIELDS and v not in (None, "")}
    fields.setdefault("role", profile.get("target_role") or profile.get("current_role") or "")
    fields.setdefault("level", _level(float(profile.get("years_experience") or 0)))
    if isinstance(fields.get("focus"), list):
        fields["focus"] = ", ".join(str(t) for t in fields["focus"])
    return InterviewRequest.model_validate(fields)


def card_data(launch: InterviewLaunch) -> dict[str, Any]:
    return {"launch_id": str(launch.pk), "status": launch.status, "config": launch.config,
            "interview_id": launch.session_id or None, "url": launch.join_url or None}


def propose(actor: ActorRef, conversation: Conversation, message: Message, args: dict[str, Any],
            profile: dict[str, Any], thread_id: str) -> CapabilityResult:
    try:
        request = _request(args, profile)
    except ValidationError:
        return CapabilityResult(capability="interview_launch", status="needs_info",
                                text="Which role should the interview be for?")
    InterviewLaunch.objects.filter(conversation=conversation, status=InterviewLaunch.Status.PROPOSED).update(
        status=InterviewLaunch.Status.DECLINED, error="superseded by a newer proposal")
    launch = InterviewLaunch.objects.create(conversation=conversation, message=message,
                                            config=request.model_dump(mode="json"), thread_id=thread_id)
    text = (f"I can set up a **{request.level} mock voice interview** for **{request.role}** "
            f"({request.questions} questions, up to {request.max_minutes} minutes). Please confirm below.")
    return CapabilityResult(capability="interview_launch", status="awaiting_confirmation", text=text,
                            cards=[Card(type="interview_confirmation", data=card_data(launch))],
                            data={"launch_id": str(launch.pk)})


def confirm(actor: ActorRef, launch_id: str, accept: bool, consents: list[str]) -> CapabilityResult:
    launch = InterviewLaunch.objects.filter(pk=launch_id, conversation__user_id=user_id(actor)).first()
    if launch is None:
        raise NotFound()
    if launch.status == InterviewLaunch.Status.LAUNCHED:  # a repeated confirmation: the same interview
        return _launched(launch)
    if launch.status != InterviewLaunch.Status.PROPOSED:
        raise Conflict("This interview proposal is no longer open.")
    if not accept:
        launch.status = InterviewLaunch.Status.DECLINED
        launch.save(update_fields=["status", "updated_at"])
        return CapabilityResult(capability="interview_launch", text="No problem - I haven't set anything up.")
    uid = str(user_id(actor))
    try:
        started = client().start(InterviewRequest.model_validate(launch.config), candidate={"ref": uid},
                                 metadata={"source": "coach", "user_id": uid,
                                           "coach_conversation": str(launch.conversation_id),
                                           "coach_launch": str(launch.pk)})
    except KnxtError as e:
        launch.status, launch.error = InterviewLaunch.Status.FAILED, e.detail[:200]
        launch.save(update_fields=["status", "error", "updated_at"])
        return CapabilityResult(capability="interview_launch", status="error",
                                text=f"I couldn't create the interview: {e.detail}")
    launch.status, launch.session_id, launch.join_url = (InterviewLaunch.Status.LAUNCHED, started.interview_id,
                                                         started.join_url)
    launch.save(update_fields=["status", "session_id", "join_url", "updated_at"])
    return _launched(launch)


def _launched(launch: InterviewLaunch) -> CapabilityResult:
    return CapabilityResult(capability="interview_launch",
                            text="Your interview is ready. Open it when you're set - it runs in AI Interview, and "
                                 "I'll bring the summary back here when you finish.",
                            cards=[Card(type="interview_launched", data=card_data(launch))],
                            data={"interview_id": launch.session_id})
