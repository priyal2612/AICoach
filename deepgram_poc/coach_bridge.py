"""The AI Coach side of the Deepgram Voice Agent: who the candidate is, the interviewer's instructions, and the
scorecard afterwards. Synchronous Django code: the server calls it with asyncio.to_thread.

* start(): the same as the coach's live interview start (quota reserved, an Interview row), and the instructions are
  the coach's own live interviewer prompt (coach.prompts.live_prompt) with the candidate's profile, plus the voice
  agent's rule for ending.
* save_and_score(): writes the spoken question/answer turns on the Interview, then runs the coach's live wrap-up
  (every answer graded alongside the scorecard; coach.services.live.finish). Those LLM calls go through the coach's
  AI gateway, tagged interview:<id>, so their tokens and cost come back in usage_summary.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from django.contrib.auth import get_user_model

from coach import context, prompts
from coach import serializers as ser
from coach.models import Interview
from coach.platform import ai
from coach.platform.actor import ActorRef
from coach.services import live

APP_NOTE = prompts.APP_NOTE  # starts every message from the app (not the candidate)
LANGUAGE = "en-IN"  # Aura-2 has no Hindi, Telugu or Tamil voice: the interviewer speaks English
# What Nova-3 listens for (DEEPGRAM_STT_LANGUAGE or the page): multi = English and Hindi mixed (code-switching).
STT_LANGUAGES = ("multi", "en", "en-IN", "hi")
FINISH_FUNCTION = {
    "name": "finish_interview",
    "description": "Call this once, right after your closing words, when the candidate has answered the last "
                   "question or asks to stop. It ends the call and starts the scorecard.",
    "parameters": {"type": "object", "properties": {
        "reason": {"type": "string", "enum": ["all_questions_answered", "candidate_stopped"]}},
        "required": ["reason"]},
}
VOICE_AGENT_RULES = """

Ending the interview: after the candidate answers question {total}, do not ask another question. Say one or two
short, warm closing sentences (thank them; their scorecard is on the way), then call the function finish_interview.
If the candidate asks to stop early, say one short goodbye and call finish_interview."""
MIXED_LANGUAGE_RULES = """

The candidate may answer in Hindi, in English or in a mix of the two (Hinglish); their answers can reach you in
Devanagari or in Latin script. Understand and judge the answer whatever language it is in, and never ask them to
switch to English. Always reply in English, because your voice can only speak English."""


def listens_beyond_english(stt_language: str) -> bool:
    """True when Nova-3 transcribes more than English (hi, multi): the interviewer is told to expect it."""
    return not stt_language.lower().startswith("en")


@dataclass
class Session:
    actor: ActorRef
    interview: Interview
    prompt: str


def resolve_actor(user_ref: str) -> ActorRef:
    """A username or user UUID, as the coach's dev auth (X-User-Id) takes it."""
    users = get_user_model().objects.filter(is_active=True)
    try:
        user = users.filter(pk=uuid.UUID(user_ref)).first()
    except ValueError:
        user = users.filter(username=user_ref).first()
    if user is None:
        raise LookupError(f"No user {user_ref!r}: run `uv run python manage.py seed_demo` in backend/.")
    return ActorRef.user(user.pk)


def start(user_ref: str, role: str, seniority: str, interview_type: str, num_questions: int,
          jd_text: str = "", stt_language: str = "en") -> Session:
    actor = resolve_actor(user_ref)
    iv = live.start(actor, role, seniority, interview_type, num_questions, LANGUAGE, jd_text)
    prompt = prompts.live_prompt(role=iv.role, seniority=iv.seniority, interview_type=iv.interview_type,
                                 language=iv.language, total=iv.num_questions, jd_text=iv.jd_text,
                                 candidate=context.get_snapshot(actor))
    prompt += VOICE_AGENT_RULES.format(total=iv.num_questions)
    if listens_beyond_english(stt_language):
        prompt += MIXED_LANGUAGE_RULES
    return Session(actor=actor, interview=iv, prompt=prompt)


def opening_note() -> str:
    """What the app tells the interviewer once the call is up (the coach's live interview sends the same)."""
    return f"{prompts.APP_NOTE} {live.START}"


def save_and_score(session: Session, turns: list[dict[str, str]]) -> tuple[dict[str, Any], dict[str, Any]]:
    """The answered turns saved, graded and scored: (the interview as the coach's API returns it, its AI usage)."""
    iv, actor = session.interview, session.actor
    ref = f"interview:{iv.pk}"
    with ai.usage_ref(ref):
        answered = [t for t in turns if t.get("answer", "").strip()]
        for n, t in enumerate(answered, start=1):
            iv.turns.create(n=n, question=t.get("question", "").strip(), answer=t["answer"].strip())
        iv.save()
        if answered:
            live.finish(actor, iv)
    iv.refresh_from_db()
    return ser.interview(iv), ai.usage_summary(ref)
