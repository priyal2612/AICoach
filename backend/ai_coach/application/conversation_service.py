"""Chat use cases: send a message (one graph run), confirm or decline a proposed interview (resumes that run).

Each message is idempotent per client key (a retried send returns the first reply). The candidate's message and
the reply are business records saved here; the graph checkpoint only lets a paused run (an interview awaiting
confirmation) continue in a later request.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from django.db import transaction
from langgraph.types import Command

from ai_coach.domain.entities import Card, ChatReply
from ai_coach.models import Conversation, InterviewLaunch, Message
from ai_coach.orchestration import graph as coach_graph
from ai_coach.orchestration.output_assembler import assemble
from platform_core.errors import Conflict, NotFound
from platform_core.graph_runtime.checkpointing import deferred_writes
from platform_core.graph_runtime.execution_config import run_config
from platform_core.host import billing
from platform_core.security.actor import ActorRef, user_id


def conversation_for(actor: ActorRef, conversation_id: UUID | str) -> Conversation:
    c = Conversation.objects.filter(pk=conversation_id, user_id=user_id(actor)).first()
    if c is None:
        raise NotFound()
    return c


def create(actor: ActorRef, title: str = "") -> Conversation:
    return Conversation.objects.create(user_id=user_id(actor), title=title[:200])


def _reply(conversation: Conversation, message: Message, state: dict[str, Any], since: int = 0) -> ChatReply:
    text, cards, capabilities = assemble(state, since)
    pending = state.get("launch_id") if "__interrupt__" in state else None
    reply = Message.objects.create(conversation=conversation, role="assistant", content=text,
                                   cards=[c.model_dump(mode="json") for c in cards],
                                   trace=[{"capability": c} for c in capabilities])
    return ChatReply(conversation_id=conversation.pk, message_id=reply.pk, text=text, cards=cards,
                     mode=(state.get("plan") or {}).get("mode", "single"), capabilities=capabilities,
                     awaiting_confirmation=UUID(pending) if pending else None)


def _replay(conversation: Conversation, message: Message) -> ChatReply:
    reply = conversation.messages.filter(role="assistant", created_at__gte=message.created_at).first()
    if reply is None:
        raise Conflict("This message is still being answered.")
    launch = message.launches.filter(status=InterviewLaunch.Status.PROPOSED).first()
    return ChatReply(conversation_id=conversation.pk, message_id=reply.pk, text=reply.content,
                     cards=[Card.model_validate(c) for c in reply.cards], mode="replay",
                     capabilities=[t["capability"] for t in reply.trace],
                     awaiting_confirmation=launch.pk if launch else None)


def send(actor: ActorRef, conversation_id: UUID | str, text: str, key: str = "") -> ChatReply:
    conversation = conversation_for(actor, conversation_id)
    if key:
        earlier = conversation.messages.filter(role="user", idempotency_key=key).first()
        if earlier is not None:
            return _replay(conversation, earlier)
    with transaction.atomic():
        # a new message closes any interview proposal still waiting in this conversation
        InterviewLaunch.objects.filter(conversation=conversation, status=InterviewLaunch.Status.PROPOSED).update(
            status=InterviewLaunch.Status.DECLINED, error="the candidate moved on")
        message = Message.objects.create(conversation=conversation, role="user", content=text, idempotency_key=key)
        if not conversation.title:
            conversation.title = text[:60]
            conversation.save(update_fields=["title", "updated_at"])
    thread = f"coach:{conversation.pk}:{message.pk}"
    with billing.reserve(actor, "coach"), deferred_writes(thread):
        state = coach_graph.graph().invoke(
            {"conversation_id": str(conversation.pk), "message_id": str(message.pk), "message": text, "results": []},
            run_config(actor, thread_id=thread, graph="coach"))
    return _reply(conversation, message, state)


def decide_launch(actor: ActorRef, conversation_id: UUID | str, launch_id: UUID | str, accept: bool,
                  consents: list[str]) -> ChatReply:
    """The candidate confirmed or declined a proposed interview: the paused run continues from its checkpoint."""
    conversation = conversation_for(actor, conversation_id)
    launch = conversation.launches.filter(pk=launch_id).first()
    if launch is None:
        raise NotFound()
    if launch.status != InterviewLaunch.Status.PROPOSED:
        raise Conflict(f"This interview proposal is {launch.status}.")
    with deferred_writes(launch.thread_id):
        state = coach_graph.graph().invoke(Command(resume={"accept": accept, "consents": consents}),
                                           run_config(actor, thread_id=launch.thread_id, graph="coach"))
    return _reply(conversation, launch.message, state, since=state.get("shown", 0))


def answer_intake(actor: ActorRef, conversation_id: UUID | str, goal: str, goal_type: str,
                  answers: Any) -> ChatReply:
    """The candidate tapped the intake chips (hours a week, target readiness) under a plan request: save the answers
    for every later plan, then build the plan - with the gaps ranked earlier in this conversation, when there are
    any - and post it to the chat as the Coach's reply. No router call: the request is already known."""
    from ai_coach.capabilities.plan import intake
    from ai_coach.capabilities.roadmap import service as roadmaps
    from ai_coach.capabilities.roadmap.schemas import RoadmapArgs
    from platform_core.host.context import get_snapshot

    conversation = conversation_for(actor, conversation_id)
    prefs = intake.save(actor, answers)
    gaps: list[dict[str, Any]] = []
    for m in conversation.messages.filter(role="assistant").order_by("-created_at")[:10]:
        card = next((c for c in m.cards if c.get("type") == "skill_gaps"), None)
        if card:
            gaps = card["data"].get("gaps") or []
            break
    args = RoadmapArgs.model_validate({"goal": goal, "goal_type": goal_type, "hours_band": prefs.hours_band,
                                       "readiness": prefs.readiness})
    r = roadmaps.create(actor, args, get_snapshot(actor), gaps=gaps)
    result = roadmaps.result(r)
    with transaction.atomic():
        Message.objects.create(conversation=conversation, role="user",
                               content=f"{intake.label('hours_band', prefs.hours_band)} a week · "
                                       f"{intake.label('readiness', prefs.readiness)}")
        reply = Message.objects.create(conversation=conversation, role="assistant", content=result.text,
                                       cards=[c.model_dump(mode="json") for c in result.cards],
                                       trace=[{"capability": "roadmap"}])
    return ChatReply(conversation_id=conversation.pk, message_id=reply.pk, text=result.text, cards=result.cards,
                     mode="single", capabilities=["roadmap"])
