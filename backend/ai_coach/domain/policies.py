"""The Coach's rules - enforced in code, whatever the router model proposes.

* CONTEXT: each capability receives only the context it needs (data minimisation). Every one gets the profile facts
  (roles, projects, certifications - never the name, contacts or pay); the resume text goes to the resume
  capabilities, and to guidance only when its agent asks (the get_resume tool); the conversation only to the router
  and guidance; nothing goes to the AI Interview service but a validated interview request and stable ids.
* DEPENDS_ON: capabilities that use another's output must run after it, never in parallel.
* Limits: at most MAX_STEPS capabilities per turn; one interview launch per turn.
* Truthfulness: resume output may only state facts found in the candidate's own material (validators enforce it).
"""

from __future__ import annotations

from django.conf import settings

CAPABILITIES = ("guidance", "roadmap", "interview_qna", "resume_checker", "resume_builder", "interview_launch",
                "skill_gaps", "artifact", "outreach", "drill", "plan_update")
MAX_STEPS = 3

CONTEXT: dict[str, set[str]] = {
    "router": {"profile", "conversation"},
    "guidance": {"profile", "conversation", "interview_summaries"},
    "roadmap": {"profile", "earlier_gaps"},  # the gaps last shown in this conversation, to plan against
    "interview_qna": {"profile"},
    "resume_checker": {"resume", "profile"},
    "resume_builder": {"resume", "profile"},
    "interview_launch": {"profile"},
    "skill_gaps": {"profile"},
    "artifact": {"profile"},
    "outreach": {"profile"},
    "drill": {"profile"},
    "plan_update": {"profile"},
}

# capability -> capabilities whose results it reads when they ran earlier in the same turn
DEPENDS_ON: dict[str, set[str]] = {
    "resume_builder": {"resume_checker"},
    "roadmap": {"resume_checker", "skill_gaps"},  # a plan targets the ranked gaps, top first
    "guidance": {"resume_checker", "roadmap"},
    "interview_launch": {"resume_checker"},  # "review my resume, then run a mock interview": in that order
}

# what the Coach may set when it proposes an interview (integrations/interview_client.InterviewRequest); anything
# else is the AI Interview service's default
LAUNCH_FIELDS = ("role", "level", "company", "questions", "focus", "language", "max_minutes")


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
