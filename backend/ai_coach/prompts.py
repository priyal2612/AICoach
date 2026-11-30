"""AI Coach's AI tasks, registered with the gateway at startup (AiCoachConfig.ready). Each task's instructions are a
versioned text file next to the capability that uses it. A registered version never changes: add `<name>_v2.txt`.

Model decisions vs deterministic code:
    model:          coach_route (which capabilities, in which mode), coach_guidance (an agent choosing read tools),
                    and one bounded call per capability (roadmap, Q&A, resume check, resume build/improve)
    deterministic:  plan validation (allow-list, max steps, dependency order), context minimisation, scheduling,
                    feasibility, catalog-only links, truthfulness checks, score anchoring, credits, the interview
                    launch (configuration, consent and charge are confirmed by the candidate)
"""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel

from ai_coach.capabilities.guidance import tools as guidance_tools
from ai_coach.capabilities.interview_qna.schemas import AnswerFeedbackOut, QuestionsOut
from ai_coach.capabilities.resume_builder.schemas import ResumeDraftOut
from ai_coach.capabilities.resume_checker.schemas import CheckOut
from ai_coach.capabilities.roadmap.schemas import RoadmapOut
from ai_coach.orchestration.router import RoutePlan
from platform_core.llm import gateway as ai
from platform_core.llm.prompts import agent_template, read, with_system
from platform_core.llm.schemas import AgentStep

HERE = Path(__file__).resolve().parent
CAP = HERE / "capabilities"
ROUTE, GUIDANCE, ROADMAP = "coach_route", "coach_guidance", "coach_roadmap"
QNA_QUESTIONS, QNA_FEEDBACK = "coach_qna_questions", "coach_qna_feedback"
RESUME_CHECK, RESUME_BUILD, RESUME_IMPROVE = "coach_resume_check", "coach_resume_build", "coach_resume_improve"

TASKS: dict[str, tuple[Path, type[BaseModel]]] = {
    ROUTE: (HERE / "orchestration/prompts/router_v1.txt", RoutePlan),
    ROADMAP: (CAP / "roadmap/prompts/roadmap_v1.txt", RoadmapOut),
    QNA_QUESTIONS: (CAP / "interview_qna/prompts/questions_v1.txt", QuestionsOut),
    QNA_FEEDBACK: (CAP / "interview_qna/prompts/feedback_v1.txt", AnswerFeedbackOut),
    RESUME_CHECK: (CAP / "resume_checker/prompts/review_v1.txt", CheckOut),
    RESUME_BUILD: (CAP / "resume_builder/prompts/build_v1.txt", ResumeDraftOut),
    RESUME_IMPROVE: (CAP / "resume_builder/prompts/improve_v1.txt", ResumeDraftOut),
}


def templates() -> dict[str, tuple[str, type[BaseModel]]]:
    out = {task: (with_system(read(path)), model) for task, (path, model) in TASKS.items()}
    out[GUIDANCE] = (agent_template(read(CAP / "guidance/prompts/guidance_v1.txt"), guidance_tools.SPECS), AgentStep)
    return out


def register() -> None:
    for task, (template, model) in templates().items():
        ai.register_prompt(task, "v1", template, model)
