"""AI Interview's AI tasks, registered with the gateway at startup (AiInterviewConfig.ready), as every knxt app does
in its prompts.py. Each task's instructions are a versioned text file next to the code that uses it; this file pairs
them with their output models. A registered version never changes: add `<name>_v2.txt` and register v2.

Which calls use a model and which don't:
    model:          interview_plan, interview_question, interview_evaluate (conversational), interview_turn (voice:
                    has the candidate finished, are they thinking, do they want the question repeated?),
                    interview_mcq_generate (only when the reviewed bank runs short), interview_answer_review
                    (one per answer) and interview_report (both background)
    deterministic:  MCQ selection and scoring, timers, question limits, follow-up limits, transitions, credits
"""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel

from ai_interview.evaluation.schemas import AnswerReview, ReportOutV2
from ai_interview.modes.conversational.schemas import PlanOut, QuestionOut, QuickEvaluation, TurnJudgement
from ai_interview.modes.mcq.schemas import McqItemsOut
from platform_core.llm import gateway as ai
from platform_core.llm.prompts import read, with_system

HERE = Path(__file__).resolve().parent
PLAN, QUESTION, EVALUATE = "interview_plan", "interview_question", "interview_evaluate"
MCQ_GENERATE, REPORT, TURN = "interview_mcq_generate", "interview_report", "interview_turn"
ANSWER_REVIEW = "interview_answer_review"
CONV = HERE / "modes/conversational/prompts"

# task -> (instruction file, output model); the version is the file's suffix (question_v2.txt -> v2). Earlier files
# stay in the repository unchanged; the newest version is the one registered and run.
TASKS: dict[str, tuple[Path, type[BaseModel]]] = {
    PLAN: (CONV / "planner_v2.txt", PlanOut),  # v2: plans for the configured role, not one from the profile
    QUESTION: (CONV / "question_v2.txt", QuestionOut),  # v2: sounds like a person: an opening, transitions
    EVALUATE: (CONV / "evaluate_v2.txt", QuickEvaluation),  # v2: next_move (follow_up | next | wrap_up)
    TURN: (CONV / "turn_v1.txt", TurnJudgement),
    MCQ_GENERATE: (HERE / "modes/mcq/prompts/generate_v1.txt", McqItemsOut),
    ANSWER_REVIEW: (HERE / "evaluation/prompts/answer_review_v1.txt", AnswerReview),
    REPORT: (HERE / "evaluation/prompts/report_v2.txt", ReportOutV2),  # v2: explains code-computed scores
}
# The interviewer speaks English only. The session language is what the candidate answers in (speech-to-text):
# English, or Hindi / Hinglish.
ANSWER_LANGUAGES = {"en-IN": "English", "hi-IN": "Hindi or Hinglish"}


def version(path: Path) -> str:
    return path.stem.rsplit("_", 1)[-1]


def templates() -> dict[str, tuple[str, type[BaseModel]]]:
    return {task: (with_system(read(path)), model) for task, (path, model) in TASKS.items()}


def register() -> None:
    for task, (path, model) in TASKS.items():
        ai.register_prompt(task, version(path), with_system(read(path)), model)
