"""The Coach's rules - enforced in code, whatever the router model proposes.

* CONTEXT: each capability receives only the context it needs (data minimisation). The resume text goes only to the
  resume capabilities; the conversation only to the router and guidance; nothing goes to AI Interview but a
  validated configuration and stable ids.
* DEPENDS_ON: capabilities that use another's output must run after it, never in parallel.
* Limits: at most MAX_STEPS capabilities per turn; one interview launch per turn.
* Truthfulness: resume output may only state facts found in the candidate's own material (validators enforce it).
"""

from __future__ import annotations

from django.conf import settings

CAPABILITIES = ("guidance", "roadmap", "interview_qna", "resume_checker", "resume_builder", "interview_launch")
MAX_STEPS = 3

CONTEXT: dict[str, set[str]] = {
    "router": {"profile", "conversation"},
    "guidance": {"profile", "conversation", "interview_summaries"},
    "roadmap": {"profile"},
    "interview_qna": {"profile"},
    "resume_checker": {"resume", "profile"},
    "resume_builder": {"resume", "profile"},
    "interview_launch": {"profile"},
}

# capability -> capabilities whose results it reads when they ran earlier in the same turn
DEPENDS_ON: dict[str, set[str]] = {
    "resume_builder": {"resume_checker"},
    "roadmap": {"resume_checker"},
    "guidance": {"resume_checker", "roadmap"},
    "interview_launch": {"resume_checker"},  # "review my resume, then run a mock interview": in that order
}

# what the Coach may set when it proposes an interview; anything else is AI Interview's default
LAUNCH_FIELDS = ("assessment_mode", "interaction_channel", "purpose", "role", "seniority", "focus", "topics",
                 "question_limit", "language", "interviewer_visual", "recording_enabled")


def max_parallel() -> int:
    return int(getattr(settings, "AI_COACH_MAX_PARALLEL", 3))


def can_run_in_parallel(capabilities: list[str]) -> bool:
    """Independent steps only: none reads another's output, no interview launch (it waits for the candidate's
    confirmation), and parallelism is enabled."""
    if len(capabilities) < 2 or len(capabilities) > max_parallel():
        return False
    present = set(capabilities)
    if "interview_launch" in present:
        return False
    return not any(DEPENDS_ON.get(c, set()) & present for c in capabilities)
