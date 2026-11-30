"""The tools the chat agents may call, and the agent team. Static, so each agent's prompt (coach/prompts.py) lists its
tools once, at registration - knxt prompt templates never change after they are registered.

Ids are UUIDs as text. The model never reaches the network, other users' data or any write not listed here.
"""

from __future__ import annotations

from typing import Any

_S: dict[str, Any] = {"type": "string"}
_ID: dict[str, Any] = {"type": "string", "description": "an id from an earlier tool result"}
LEVEL: dict[str, Any] = {"type": "string", "enum": ["beginner", "intermediate", "advanced"]}


def _spec(name: str, description: str, properties: dict[str, Any] | None = None,
          required: list[str] | None = None) -> dict[str, Any]:
    return {"name": name, "description": description,
            "input_schema": {"type": "object", "properties": properties or {}, "required": required or []}}


# ---- read and helper tools (coach/tools.py)
READ_SPECS = [
    _spec("get_profile_snapshot", "Current candidate facts (skills, years, roles)."),
    _spec("search_resources", "Search the verified learning-resource catalog.",
          {"skill": _S, "level": _S, "type": _S}, ["skill"]),
    _spec("search_jobs", "Search platform jobs by keyword.", {"query": _S}, ["query"]),
    _spec("get_job", "Get one platform job by id.", {"job_id": _ID}, ["job_id"]),
    _spec("list_my_roadmaps", "The candidate's roadmaps with progress (use for 'continue my plan', 'what next')."),
    _spec("get_roadmap", "Read one of the candidate's roadmaps, including step ids and statuses.",
          {"roadmap_id": _ID}, ["roadmap_id"]),
    _spec("update_step_status", "Set a roadmap step's status (todo, in_progress, done, skipped).",
          {"step_id": _ID, "status": {"type": "string", "enum": ["todo", "in_progress", "done", "skipped"]}},
          ["step_id", "status"]),
    _spec("get_question_set", "Cached practice questions for a topic and level (no answer keys).",
          {"topic": _S, "level": _S}, ["topic"]),
    _spec("save_memory", "Store a durable fact the candidate has confirmed.",
          {"kind": {"type": "string", "enum": ["goal", "preference", "weak_topic", "fact"]}, "text": _S},
          ["kind", "text"]),
]

# ---- feature tools (coach/services/chat.py, Agent.t_*)
FEATURE_SPECS = [
    _spec("create_roadmap", "Build and save a personalised learning roadmap (shown as a card with steps and verified "
          "links). Use when the candidate wants a learning or study plan for a skill or role.",
          {"topic": {"type": "string", "description": "skill or role, e.g. 'SQL' or 'Data Analyst'"}, "level": LEVEL,
           "hours_per_week": {"type": "integer"}, "target_role": _S}, ["topic"]),
    _spec("generate_practice", "Create practice questions the candidate answers and gets graded on in the chat. Use "
          "when they want to practise, be quizzed or tested on a topic.", {"topic": _S, "level": LEVEL}, ["topic"]),
    _spec("start_mock_interview", "Start a mock interview in this chat. Returns the first question; the candidate's "
          "next messages are their answers.",
          {"role": _S, "seniority": {"type": "string", "enum": ["junior", "mid", "senior"]},
           "interview_type": {"type": "string", "enum": ["technical", "behavioral", "mixed"]},
           "use_pasted_jd": {"type": "boolean", "description": "true if the candidate's message contains a job "
                                                               "description"}}, ["role"]),
    _spec("check_job_fit", "Score how well the candidate fits ONE specific job, with evidence and gaps. If the "
          "candidate names a job or company, first call search_jobs to find its job_id (do not ask them to paste "
          "it); use use_pasted_jd=true only when the message itself contains a job description.",
          {"job_id": _ID, "use_pasted_jd": {"type": "boolean"}}),
    _spec("review_resume", "Run a full scored resume review (slow, limited by plan). ONLY when the candidate "
          "explicitly asks to review, score or audit their whole resume. Do NOT use it to answer questions about the "
          "resume (fit, gaps, weak points, rewriting a bullet): the resume text is already in your input, so answer "
          "those yourself. Uses the saved resume, or the message when use_pasted_resume=true.",
          {"use_pasted_resume": {"type": "boolean"}, "job_id": {**_ID, "description": "optional target job"}}),
    _spec("modify_resume", "Rewrite the candidate's saved resume into an improved version they can download (.docx): "
          "tailor it to a role or job, strengthen bullets, restructure or shorten it, following their instructions. "
          "Use when they want their resume modified, rewritten, tailored or rebuilt (not just reviewed).",
          {"instructions": {"type": "string", "description": "what to change, in the candidate's words"},
           "target_role": _S, "job_id": {**_ID, "description": "platform job to tailor it to"}}),
]
INTERVIEW_SPECS = [
    _spec("submit_interview_answer", "Only while interview_in_progress is set: submit the candidate's latest message, "
          "verbatim, as their answer to the current question. Returns feedback and the next question, or the "
          "scorecard."),
    _spec("finish_interview", "Only while interview_in_progress is set: end the mock interview now and produce the "
          "scorecard."),
]
ALL_SPECS = {t["name"]: t for t in READ_SPECS + FEATURE_SPECS + INTERVIEW_SPECS}
INTERVIEW_TOOLS = {t["name"] for t in INTERVIEW_SPECS}

# ---- the agent team: a supervisor delegates to specialists, each with only its domain's tools
SPECIALISTS: dict[str, dict[str, Any]] = {
    "career_advisor": {"label": "Career Advisor", "icon": "🧭",
                       "tools": ["get_profile_snapshot", "search_jobs", "get_job", "search_resources",
                                 "list_my_roadmaps", "save_memory"],
                       "desc": "Career direction: which roles suit the candidate, career switches, job search "
                               "strategy, what to do next. Can browse platform jobs and learning resources."},
    "job_matcher": {"label": "Job Match Analyst", "icon": "🎯",
                    "tools": ["search_jobs", "get_job", "check_job_fit", "get_profile_snapshot"],
                    "desc": "Finds platform jobs and scores the candidate's fit for ONE specific job (named, picked "
                            "or pasted), with evidence and gaps."},
    "learning_coach": {"label": "Learning Coach", "icon": "📚",
                       "tools": ["create_roadmap", "generate_practice", "list_my_roadmaps", "get_roadmap",
                                 "update_step_status", "search_resources", "get_question_set"],
                       "desc": "Learning roadmaps, practice quizzes, progress on existing roadmaps, learning "
                               "resources."},
    "interview_coach": {"label": "Interview Coach", "icon": "🎤",
                        "tools": ["start_mock_interview", "submit_interview_answer", "finish_interview"],
                        "desc": "Runs mock interviews: starts one, submits the candidate's answer to the current "
                                "question, or finishes with a scorecard."},
    "resume_expert": {"label": "Resume Expert", "icon": "📄",
                      "tools": ["review_resume", "modify_resume", "get_profile_snapshot", "search_jobs", "get_job"],
                      "desc": "Resume questions and weak points, a full scored review when requested, and the resume "
                              "modifier: rewrites the resume (tailored to a role or job) as a downloadable document."},
}
DELEGATE_SPECS = [
    _spec(f"ask_{key}", f"Delegate to the {spec['label']} agent. {spec['desc']}",
          {"task": {"type": "string", "description": "precise instruction: what to do and the details you know "
                                                     "(skill, level, hours, role, job, company)"},
           "notes": {"type": "string", "description": "findings from other agents this one should use"}}, ["task"])
    for key, spec in SPECIALISTS.items()]
SINGLE_AGENT_SPECS = READ_SPECS + FEATURE_SPECS + INTERVIEW_SPECS

# first specialist that owns a tool (the offline fake supervisor uses it)
TOOL_TO_AGENT: dict[str, str] = {}
for _key, _spec_ in SPECIALISTS.items():
    for _tool in _spec_["tools"]:
        TOOL_TO_AGENT.setdefault(_tool, _key)
TOOL_TO_AGENT["search_jobs"] = TOOL_TO_AGENT["get_job"] = "job_matcher"


def specialist_specs(key: str) -> list[dict[str, Any]]:
    return [ALL_SPECS[name] for name in SPECIALISTS[key]["tools"]]
