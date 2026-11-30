"""Question bank access for the MCQ mode. Generated items are validated (4 options, one correct answer, no
duplicates) and stored as unreviewed, so a person can review them later; the answer key never leaves the server."""

from __future__ import annotations

from ai_interview import prompts
from ai_interview.models import InterviewSession, QuestionBankItem
from ai_interview.modes.mcq.schemas import McqItemsOut
from platform_core.errors import KnxtError
from platform_core.llm import gateway as ai
from platform_core.security.actor import ActorRef


class NoQuestions(KnxtError):
    status, code, title = 503, "ai_unavailable", "No questions are available for this topic right now"


def generate(actor: ActorRef, session: InterviewSession, topic: str, level: str,
             exclude: list[str], count: int = 5) -> list[QuestionBankItem]:
    seen = set(QuestionBankItem.objects.filter(pk__in=exclude).values_list("question", flat=True))
    out = ai.generate(actor, prompts.MCQ_GENERATE, {"topic": topic, "difficulty": level, "role": session.role,
                                                     "count": count, "exclude": sorted(seen)[:30]}, McqItemsOut)
    items = []
    for item in out.items:
        options = [o.strip() for o in item.options]
        if len(set(options)) != 4 or item.question.strip() in seen or not item.explanation.strip():
            continue  # reject malformed items instead of asking them
        items.append(QuestionBankItem.objects.create(
            topic=topic, difficulty=level, question=item.question.strip(), options=options,
            correct_index=item.correct_index, explanation=item.explanation.strip(), reviewed=False, source="generated"))
    if not items:
        raise NoQuestions()
    return items
