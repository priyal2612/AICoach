"""Turn-taking in voice and video interviews: the candidate has paused - are they done?

The browser sends what was said after each pause. This decides, like a considerate interviewer:

    complete    they have finished (or said they don't know / want to skip): answer it
    incomplete  they are mid-thought ("...and", "there are three reasons, first"): stay quiet, keep listening
    need_time   "let me think", "one second": reassure them and wait
    clarify     "can you repeat that?", "what do you mean by X?": restate or explain, then listen again
    background  other people talking, a TV, a side conversation: ask for a quiet place; nothing is answered

A long, finished-sounding answer is accepted without a model call (it is on the live path); everything else gets one
small model call (interview_turn). If the model is unavailable the answer counts as complete: turn-taking must never
block an interview.
"""

from __future__ import annotations

import logging
import re

from ai_interview import prompts
from ai_interview.models import InterviewSession, Turn
from ai_interview.modes.conversational.schemas import TurnJudgement
from platform_core.llm import gateway as ai
from platform_core.security.actor import ActorRef

__all__ = ["TurnJudgement", "judge"]

log = logging.getLogger(__name__)

# The model is asked only when it's genuinely unclear (short answers, a trailing "and...", a request); a normal
# answer is taken as finished at once - the live path can't spare a model call per pause.
CLEARLY_DONE_WORDS = 12
# a connective at the very end: probably mid-sentence -> ask the model. ("that", "then", "like" ... end sentences too
# often to count: "we use that for that." is finished.)
_TRAILS_OFF = re.compile(r"\b(and|so|because|but|or|matlab|aur|toh|ki)\s*[,.…-]*\s*$", re.I)
# a filler at the very end ("..., uh."): still thinking -> keep listening, no model call needed
_FILLER_END = re.compile(r"\b(u+h+|u+m+|e+r+m*|hmm+|mm+)\s*[,.…-]*\s*$", re.I)
_ASKS_SOMETHING = re.compile(
    r"\b(repeat|rephrase|what do you mean|one (second|sec|moment|minute)|a (moment|minute)|let me think|"
    r"give me a (moment|minute|second)|didn'?t (get|understand)|dobara|phir se|samajh nahi|ek (minute|second))\b", re.I)


def judge(actor: ActorRef, session: InterviewSession, turn: Turn, said: str) -> TurnJudgement:
    said = said.strip()
    if _FILLER_END.search(said) and not _ASKS_SOMETHING.search(said[-200:]):
        return TurnJudgement(state="incomplete")  # "... Kafka for it, uh." - give them a moment (no model call)
    if (len(said.split()) >= CLEARLY_DONE_WORDS and not _TRAILS_OFF.search(said)
            and not _ASKS_SOMETHING.search(said[-200:])):
        return TurnJudgement(state="complete")
    payload = {"question": turn.question, "transcript_so_far": said[-4000:]}
    try:
        return ai.generate(actor, prompts.TURN, payload, TurnJudgement)
    except ai.AIError:
        log.warning("turn-taking model unavailable; treating the answer as complete", exc_info=True)
        return TurnJudgement(state="complete")
