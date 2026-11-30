"""Plans the interview's topics. The plan is saved on the session, so a run can be rebuilt from the rows. The question
limit is the application's, not the model's: the plan is cut or padded to it.

Fast start: Start does not wait for a model. The plan begins as [WARMUP, PENDING, added questions]; the warm-up is
a fixed introduction asked at once, and fill() replaces PENDING with the planned topics in the background while the
candidate answers it (or right away, if the answer comes first - graph.advance).
"""

from __future__ import annotations

from django.db import transaction

from ai_interview import prompts
from ai_interview.models import InterviewSession
from ai_interview.modes.conversational.schemas import PlanOut
from ai_interview.tools.context_tools import candidate_context
from platform_core.llm import gateway as ai
from platform_core.security.actor import ActorRef

CUSTOM = "Added question"  # topic title of a question added at setup (Turn.topic starts with it)
FALLBACK = ["your background and what you are proudest of", "a recent technical problem you solved",
            "a time you disagreed with a teammate", "how you would design a feature for this role",
            "what you want to learn next"]


BATCH = 5  # open-ended interviews plan this many topics at a time, and more when they run out
WARMUP = {"title": "Introduction", "kind": "warmup"}
PENDING = {"title": "(being planned)", "kind": "pending"}


def opening(session: InterviewSession) -> list[dict[str, str]]:
    """The plan at Start: the fixed introduction, a placeholder for the planned topics, then the added questions."""
    return [WARMUP, PENDING, *_custom(session)]


def warmup_question(session: InterviewSession) -> tuple[str, str]:
    """(question, spoken line) for the opening - no model call, so the interview starts at once."""
    from ai_interview.media import speech

    question = (f"Let's start with a quick introduction - could you tell me about yourself and the experience that's "
                f"most relevant to this {session.role} role?")
    return question, speech.OPENING  # spoken role-neutral: one recording for every interview


def fill(actor: ActorRef, session_id: str) -> None:
    """Replace PENDING with the planned topics (one model call). Safe to call twice: only the first one writes."""
    session = InterviewSession.objects.get(pk=session_id)
    if PENDING not in session.plan:
        return
    rest = plan(actor, session, count=(BATCH if session.open_ended else session.question_limit) - 1,
                covered=["Introduction: tell me about yourself"], with_custom=False)
    with transaction.atomic():
        session = InterviewSession.objects.select_for_update().get(pk=session_id)
        if PENDING in session.plan:
            i = session.plan.index(PENDING)
            session.plan = [*session.plan[:i], *rest, *session.plan[i + 1:]]
            session.save(update_fields=["plan", "updated_at"])


def _custom(session: InterviewSession) -> list[dict[str, str]]:
    return [{"title": f"{CUSTOM} {i + 1}", "kind": "custom", "question": q}
            for i, q in enumerate(session.custom_questions)]


def plan(actor: ActorRef, session: InterviewSession, count: int | None = None, covered: list[str] | None = None,
         with_custom: bool = True) -> list[dict[str, str]]:
    n = count if count is not None else BATCH if session.open_ended else session.question_limit
    if n <= 0:
        return _custom(session) if with_custom else []
    payload = {**candidate_context(session), "question_limit": n, **({"covered": covered} if covered else {})}
    out = ai.generate(actor, prompts.PLAN, payload, PlanOut)
    topics = [t.model_dump() for t in out.topics][:n]
    extra = 0
    while len(topics) < n:  # the model returned fewer than asked
        title = FALLBACK[extra % len(FALLBACK)]
        topics.append({"title": title if extra < len(FALLBACK) else f"{title} (another angle)", "kind": "behavioral"})
        extra += 1
    # the questions the person setting up the interview added: asked word for word, after the planned ones
    return topics + (_custom(session) if with_custom else [])


def more(actor: ActorRef, session: InterviewSession) -> list[dict[str, str]]:
    """Open-ended interviews: the next BATCH topics, different from those already covered."""
    covered = [t["title"] for t in session.plan]
    payload = {**candidate_context(session), "question_limit": BATCH, "covered": covered[-40:]}
    out = ai.generate(actor, prompts.PLAN, payload, PlanOut)
    seen = {c.lower() for c in covered}
    fresh = [t.model_dump() for t in out.topics if t.title.lower() not in seen][:BATCH]
    return fresh or [{"title": f"{FALLBACK[len(covered) % len(FALLBACK)]} (more depth)", "kind": "behavioral"}]
