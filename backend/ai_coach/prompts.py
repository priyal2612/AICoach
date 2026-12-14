"""AI Coach's AI tasks, registered with the gateway at startup (AiCoachConfig.ready). Each task's instructions are a
versioned text file next to the capability that uses it. A registered version never changes: add `<name>_v2.txt`.

Model decisions vs deterministic code:
    model:          coach_route (which capabilities, in which mode), coach_guidance (an agent choosing read tools),
                    and one bounded call per capability (roadmap, Q&A, resume check, resume build/improve, skill
                    gaps, artifact tailoring, outreach, drill scenario and feedback)
    deterministic:  plan validation (allow-list, max steps, dependency order), context minimisation, scheduling,
                    feasibility, catalog-only links, truthfulness checks, score anchoring, credits, the interview
                    launch (configuration, consent and charge are confirmed by the candidate)
"""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel

from ai_coach.capabilities.artifacts.schemas import ArtifactOut
from ai_coach.capabilities.drills.schemas import DrillFeedbackOut, ScenarioOut
from ai_coach.capabilities.guidance import tools as guidance_tools
from ai_coach.capabilities.interview_qna.schemas import AnswerFeedbackOut, QuestionsOut
from ai_coach.capabilities.outreach.schemas import OutreachOut
from ai_coach.capabilities.resume_builder.schemas import ResumeDraftOut
from ai_coach.capabilities.resume_checker.schemas import CheckOut
from ai_coach.capabilities.roadmap.schemas import RoadmapOut
from ai_coach.capabilities.skill_gaps.schemas import GapsOut
from ai_coach.orchestration.router import RoutePlan
from platform_core.llm import gateway as ai
from platform_core.llm.prompts import agent_template, read, with_system
from platform_core.llm.schemas import AgentStep

HERE = Path(__file__).resolve().parent
CAP = HERE / "capabilities"
ROUTE, GUIDANCE, ROADMAP = "coach_route", "coach_guidance", "coach_roadmap"
QNA_QUESTIONS, QNA_FEEDBACK = "coach_qna_questions", "coach_qna_feedback"
RESUME_CHECK, RESUME_BUILD, RESUME_IMPROVE = "coach_resume_check", "coach_resume_build", "coach_resume_improve"
SKILL_GAPS, ARTIFACT, OUTREACH = "coach_skill_gaps", "coach_artifact", "coach_outreach"
DRILL_SCENARIO, DRILL_FEEDBACK = "coach_drill_scenario", "coach_drill_feedback"

TASKS: dict[str, tuple[Path, type[BaseModel]]] = {
    # v2: stays on track (declines harmful and out-of-scope requests in one line) and asks only for a detail no
    # default can cover - never twice in a row (it kept asking for role and level, and asked about a bomb request)
    # v3: the career-plan capabilities (skill gaps, artifacts, outreach, drills, plan updates)
    ROUTE: (HERE / "orchestration/prompts/router_v3.txt", RoutePlan),
    # v2: stages with concrete tasks (learn, practice, proof, outreach, drill), targeting the ranked gaps
    ROADMAP: (CAP / "roadmap/prompts/roadmap_v2.txt", RoadmapOut),
    QNA_QUESTIONS: (CAP / "interview_qna/prompts/questions_v1.txt", QuestionsOut),
    QNA_FEEDBACK: (CAP / "interview_qna/prompts/feedback_v1.txt", AnswerFeedbackOut),
    RESUME_CHECK: (CAP / "resume_checker/prompts/review_v1.txt", CheckOut),
    RESUME_BUILD: (CAP / "resume_builder/prompts/build_v1.txt", ResumeDraftOut),
    RESUME_IMPROVE: (CAP / "resume_builder/prompts/improve_v1.txt", ResumeDraftOut),
    SKILL_GAPS: (CAP / "skill_gaps/prompts/gaps_v1.txt", GapsOut),
    ARTIFACT: (CAP / "artifacts/prompts/artifact_v1.txt", ArtifactOut),
    OUTREACH: (CAP / "outreach/prompts/outreach_v1.txt", OutreachOut),
    DRILL_SCENARIO: (CAP / "drills/prompts/drill_scenario_v1.txt", ScenarioOut),
    DRILL_FEEDBACK: (CAP / "drills/prompts/drill_feedback_v1.txt", DrillFeedbackOut),
}


GUIDANCE_FILE = CAP / "guidance/prompts/guidance_v3.txt"  # v3: grounded in the profile and resume (get_resume)


def version(path: Path) -> str:
    """The version is the file's suffix (router_v2.txt -> v2)."""
    return path.stem.rsplit("_", 1)[-1]


def templates() -> dict[str, tuple[str, type[BaseModel]]]:
    out = {task: (with_system(read(path)), model) for task, (path, model) in TASKS.items()}
    out[GUIDANCE] = (agent_template(read(GUIDANCE_FILE), guidance_tools.SPECS), AgentStep)
    return out


def register() -> None:
    versions = {task: version(path) for task, (path, _) in TASKS.items()} | {GUIDANCE: version(GUIDANCE_FILE)}
    for task, (template, model) in templates().items():
        ai.register_prompt(task, versions[task], template, model)
