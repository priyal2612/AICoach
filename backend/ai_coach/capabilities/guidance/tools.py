"""The guidance agent's tools: read-only, scoped to the candidate, allow-listed. The executor refuses anything else
whatever the model asks, and never raises into the agent loop (errors go back to the model to explain)."""

from __future__ import annotations

from typing import Any

from ai_coach.capabilities.roadmap.validators import resources_for
from ai_coach.models import InterviewSummary, Roadmap
from platform_core.host import jobs
from platform_core.host.context import get_resume, get_snapshot
from platform_core.llm.prompts import tool_spec
from platform_core.security.actor import ActorRef, user_id

_S: dict[str, Any] = {"type": "string"}
SPECS = [
    tool_spec("get_profile", "The candidate's profile: headline, current and target role, years, education, skills, "
                             "about, past roles with what they did, projects and certifications."),
    tool_spec("get_resume", "The candidate's full resume text, for detail the profile summary leaves out (exact "
                            "bullets, tools used, results)."),
    tool_spec("search_jobs", "Search open platform jobs by keywords.", {"query": _S}, ["query"]),
    tool_spec("get_job", "One platform job by id.", {"job_id": _S}, ["job_id"]),
    tool_spec("my_roadmaps", "The candidate's learning roadmaps with progress."),
    tool_spec("my_interview_results", "Summaries of interviews the candidate completed (scores, what to improve)."),
    tool_spec("find_resources", "Verified learning resources for a skill.", {"skill": _S}, ["skill"]),
]
ALLOWED = {s["name"] for s in SPECS}


def executor(actor: ActorRef):
    def run(name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name not in ALLOWED:
            return {"error": f"tool {name} is not available"}
        try:
            if name == "get_profile":
                return get_snapshot(actor)
            if name == "get_resume":
                text = get_resume(actor)
                return {"resume": text} if text else {"resume": "", "note": "no resume on file"}
            if name == "search_jobs":
                return {"jobs": [{"id": j.id, "title": j.title, "company": j.company, "location": j.location}
                                 for j in jobs.search(actor, str(args["query"]))]}
            if name == "get_job":
                job = jobs.get(actor, str(args["job_id"]))
                return {"error": "not found"} if job is None else {"title": job.title, "company": job.company,
                                                                    "description": job.description[:1500]}
            if name == "my_roadmaps":
                mine = Roadmap.objects.filter(user_id=user_id(actor)).order_by("-created_at")[:5]
                return {"roadmaps": [{"goal": r.goal, "weeks": r.weeks,
                                      "done": r.steps.filter(status="done").count(), "steps": r.steps.count()}
                                     for r in mine]}
            if name == "my_interview_results":
                return {"interviews": [{"role": s.role, "mode": s.assessment_mode, "overall": s.overall,
                                        "improvements": s.improvements}
                                       for s in InterviewSummary.objects.filter(user_id=user_id(actor))
                                       .order_by("-created_at")[:5]]}
            return {"resources": resources_for([str(args["skill"])], str(args["skill"]), "beginner", limit=5)}
        except (KeyError, ValueError, TypeError) as e:
            return {"error": f"bad arguments: {e}"}
    return run
