"""Offline, deterministic AI provider (tests, and local runs without an API key).

It implements the gateway's Provider protocol - complete(ChatRequest) -> ChatResult - so it plugs in where LiteLLM
does (settings.KNXT_AI_FAKE_PROVIDER; in knxt: knxt.ai.providers.set_provider(FakeProvider())). It reads the task
input back out of the wrapped data block and answers each task with a plausible, schema-valid output that the
gateway validates like a real one. Keyword rules stand in for the model's understanding.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from collections.abc import Iterator
from typing import TYPE_CHECKING, Any

from platform_core import on_knxt

if TYPE_CHECKING or not on_knxt():
    from standalone.ai.providers.base import ChatRequest, ChatResult, StreamPiece, Transcription, Usage
else:
    from knxt.ai.providers.base import ChatRequest, ChatResult, StreamPiece, Transcription, Usage

DATA_BLOCK = re.compile(r"<(data-[0-9a-f]{16})>\n(.*)\n</\1>", re.S)
WORDS = re.compile(r"[a-z0-9+#.]{3,}")


def task_input(request: ChatRequest) -> dict[str, Any]:
    """The task input the gateway wrapped into the last user message."""
    for message in reversed(request.messages):
        found = DATA_BLOCK.search(message.get("content") or "")
        if message["role"] == "user" and found:
            return json.loads(found.group(2))  # type: ignore[no-any-return]
    return {}


def _step(reply: str = "", calls: list[tuple[str, dict[str, Any]]] | None = None) -> dict[str, Any]:
    return {"reply": reply, "tool_calls": [{"name": n, "arguments": json.dumps(a)} for n, a in calls or []]}


class FakeSpeech:
    name = "fake"
    ANSWER = "I would design it with a REST API, a cache in front of the database and clear metrics."

    def transcribe(self, model: str, audio: bytes, language: str | None, mode: str = "translate") -> Transcription:
        return Transcription(text=self.ANSWER, language=language or "en-IN")

    def synthesize(self, model: str, text: str, language: str, voice: str | None, sample_rate: int = 8000) -> bytes:
        return b""

    def synthesize_stream(self, model: str, text: str, language: str, voice: str | None,
                          sample_rate: int = 16000) -> Iterator[bytes]:
        return iter(())

    def translate(self, model: str, text: str, source: str, target: str, voice: str | None) -> str:
        return text


class FakeProvider:
    name = "fake"
    speech = FakeSpeech()

    def complete(self, request: ChatRequest) -> ChatResult:
        p = task_input(request)
        handler = getattr(self, "_" + request.task, None)
        if handler is None:
            raise KeyError(f"the fake provider has no answer for task {request.task!r}")
        text = json.dumps(handler(p))
        return ChatResult(content=text, finish_reason="stop",
                          usage=Usage(input_tokens=sum(len(m["content"]) for m in request.messages) // 4,
                                      output_tokens=len(text) // 4))

    def stream(self, request: ChatRequest) -> Iterator[StreamPiece]:
        words = ["Thanks", "for", "that.", "Here", "is", "the", "next", "question."]
        return iter([StreamPiece(text=w + " ") for w in words] + [StreamPiece(finish_reason="stop")])

    # ---- AI Coach -------------------------------------------------------------------------------------------------
    INTERVIEW_SESSION = re.compile(r"\b(mock|voice|video|live)\s+interview\b|\b(conduct|start|run|take|do|begin)\b.{0,30}"
                                   r"\binterview\b|\b(mcq|quiz|assessment|test me)\b", re.I)
    QNA = re.compile(r"\binterview questions?\b|\bprepare\b.{0,20}\binterview\b|\bimprove my answer\b", re.I)
    ROADMAP = re.compile(r"\broadmap\b|\b(learning|study) plan\b|\bi want to learn\b|\bcertification\b", re.I)
    RESUME_CHECK = re.compile(r"\b(review|check|score|evaluate)\b.{0,25}\b(resume|cv)\b", re.I)
    RESUME_BUILD = re.compile(r"\b(build|write|create|improve|rewrite|tailor)\b.{0,25}\b(resume|cv)\b|"
                              r"\b(resume|cv)\b.{0,40}\b(rewrite|improve|tailor)\b", re.I)
    ROLE = re.compile(r"\bfor (?:an? |the )?([A-Za-z][\w .+#-]{2,40}?)(?:\s+(?:role|position|job|interview)\b|[.,?!]|$)")
    KNOWN_ROLE = re.compile(r"\b(backend developer|frontend developer|data analyst|data engineer|backend|frontend)\b",
                            re.I)

    def _role(self, text: str) -> str:
        known = self.KNOWN_ROLE.search(text)
        if known:
            name = known.group(1).title()
            return name if " " in name else f"{name} Developer"
        found = self.ROLE.search(text)
        return found.group(1).strip() if found else ""

    PLAN_UPDATE = re.compile(r"\b(lighter|missed|this week|week \d+|start week|calendar|how ready|readiness|"
                             r"pay|salary|benchmarks?)\b", re.I)
    DRILL = re.compile(r"\b(drill|mock crit|role[- ]?play|pushback)\b|\bpractis?c?e\b.{0,30}\b(feedback|leadership|"
                       r"stakeholder|crit)", re.I)
    OUTREACH = re.compile(r"\b(referral|recommendation|shadow(?:ing)?|reach out|negotiat\w*|ask .{0,20} for)\b", re.I)
    ARTIFACT = re.compile(r"\b(template|outline|checklist|critique doc|positioning brief|case study|30-60-90|"
                          r"scorecard|story bank)\b", re.I)
    GAPS = re.compile(r"\b(skill gaps?|gaps|what am i missing)\b", re.I)
    ROLE_PLAN = re.compile(r"\b(?:plan|roadmap|path)\b.{0,12}?\b(?:to become|to move into|to be|into)\s+"
                           r"(?:an? )?([A-Za-z][\w ]{2,30}?)(?:\s+(?:in|by|within)\b|[.,?!]|$)", re.I)
    COMPANY = re.compile(r"\b(?:at|for)\s+([A-Z][\w]+)")
    INTERVIEW_PREP = re.compile(r"\binterview\b(?:.{0,40}?\b(?:at|of|with)\s+(\w+))?.{0,30}?"
                                r"\b(?:in|within)\s+(?:the\s+)?(?:next\s+)?(\d+)\s+days?\b", re.I)
    SHOWN_GAPS = re.compile(r"gaps for \*\*([^*]+)\*\*", re.I)

    def _coach_route(self, p: dict[str, Any]) -> dict[str, Any]:
        text = p.get("candidate_message", "")
        target = (p.get("profile") or {}).get("target_role", "")
        role = self._role(text) or target
        steps: list[dict[str, Any]] = []

        def add(cap: str, args: dict[str, Any], instruction: str = "") -> None:
            steps.append({"capability": cap, "instruction": instruction, "args_json": json.dumps(args)})

        def single(cap: str, args: dict[str, Any]) -> dict[str, Any]:
            add(cap, args)
            return {"mode": "single", "steps": steps, "clarification": ""}

        if self.DRILL.search(text):
            kind = ("mock_crit" if re.search(r"\bcrit", text, re.I) else "stakeholder_pushback"
                    if re.search(r"pushback|stakeholder", text, re.I) else "difficult_feedback"
                    if re.search(r"feedback", text, re.I) else "leadership_interview")
            return single("drill", {"kind": kind, "role": role})
        if self.ARTIFACT.search(text):
            return single("artifact", {"kind": text[:60], "role": role, "context": text[:200]})
        if self.OUTREACH.search(text):
            purpose = next((k for w, k in (("referral", "referral"), ("recommendation", "recommendation"),
                                           ("shadow", "shadowing"), ("negotiat", "negotiation"))
                            if w in text.lower()), "informational")
            company = self.COMPANY.search(text)
            return single("outreach", {"purpose": purpose, "company": company.group(1) if company else "",
                                       "role": role})
        if self.PLAN_UPDATE.search(text):
            action = next((a for w, a in (("lighter", "lighten"), ("missed", "lighten"), ("calendar", "calendar"),
                                          ("ready", "readiness"), ("pay", "benchmarks"), ("salary", "benchmarks"),
                                          ("benchmark", "benchmarks"), ("start week", "start_week"))
                           if w in text.lower()), "week")
            n = re.search(r"week (\d+)", text, re.I)
            return single("plan_update", {"action": action, **({"week": int(n.group(1))} if n else {})})
        prep = self.INTERVIEW_PREP.search(text)
        if prep:  # "I have an interview at Microsoft in 10 days": a day-by-day plan plus practice questions
            shown = [m.group(1) for t in p.get("conversation") or [] if t.get("role") == "assistant"
                     for m in self.SHOWN_GAPS.finditer(t.get("content", ""))]
            role = (self._role(text) if self.KNOWN_ROLE.search(text) else "") or (shown[-1] if shown else target)
            firm = (prep.group(1) or "").title()
            due = dt.date.fromisoformat(p["today"]) + dt.timedelta(days=int(prep.group(2)))
            add("roadmap", {"goal": f"{firm} {role} interview".strip(), "goal_type": "preparation",
                            "company": firm, "role": role, "hours_per_week": 14, "target_date": due.isoformat()})
            add("interview_qna", {"role": role, "topics": f"{firm} interview style", "count": 3})
            return {"mode": "parallel", "steps": steps, "clarification": ""}
        plan_role = self.ROLE_PLAN.search(text)
        if plan_role:
            goal = plan_role.group(1).strip().title()
            add("skill_gaps", {"role": goal})
            add("roadmap", {"goal": goal, "goal_type": "role"})
            return {"mode": "sequential", "steps": steps, "clarification": ""}
        if self.GAPS.search(text):
            return single("skill_gaps", {"role": role})

        if self.RESUME_CHECK.search(text):
            add("resume_checker", {"target": role})
        if self.RESUME_BUILD.search(text):
            build = bool(re.search(r"\b(build|create|write)\b", text, re.I))
            add("resume_builder", {"mode": "build" if build else "improve", "target_role": role,
                                   "instructions": text[:200]})
        if self.ROADMAP.search(text):
            goal = re.search(r"(?:learn|roadmap (?:for|to)|plan for)\s+([A-Za-z][\w .+#-]{1,40}?)"
                             r"(?:\s+(?:in|with|by|for)\b|[.,?!]|$)", text, re.I)
            hrs = re.search(r"(\d+)\s*(?:hours|hrs|h)\b", text, re.I)
            add("roadmap", {"goal": goal.group(1).strip() if goal else role,
                            **({"hours_per_week": int(hrs.group(1))} if hrs else {})})
        if self.INTERVIEW_SESSION.search(text):
            if not role:
                return {"mode": "clarify", "steps": [], "clarification": "Which role should the interview be for?"}
            add("interview_launch", {"role": role, "questions": 3})
        elif self.QNA.search(text):
            add("interview_qna", {"role": role, "count": 3})
        if not steps:
            add("guidance", {}, "answer the candidate")
        caps = {s["capability"] for s in steps}
        mode = "single" if len(steps) == 1 else (
            "parallel" if caps <= {"roadmap", "interview_qna", "guidance"} else "sequential")
        return {"mode": mode, "steps": steps, "clarification": ""}

    @staticmethod
    def _coach_guidance(p: dict[str, Any]) -> dict[str, Any]:
        if not p.get("tool_results"):
            return _step(calls=[("get_profile", {})])
        profile = p["tool_results"][0]["result"]
        role = profile.get("target_role") or "your next role"
        skills_ = ", ".join(s["name"] for s in profile.get("skills", [])[:3]) or "your core skills"
        past = (profile.get("experience") or [{}])[0]
        project = (profile.get("projects") or [{}])[0]
        if profile.get("career_stage") == "fresher":
            shown = f"your {project['title']} project" if project.get("title") else "a portfolio project"
            built_on = f" As a fresher, lead with {shown} and apply to entry-level and internship roles."
        elif past.get("title") and past.get("org"):
            built_on = f" Your work as {past['title']} at {past['org']} is the strongest proof you have - lead with it."
        else:
            built_on = " Your profile doesn't list past roles yet, so this is general advice - add them for a closer fit."
        return _step(f"Given your background in {skills_}, the fastest route to {role} is to close the biggest skill "
                     f"gap first, then build one portfolio project that shows it.{built_on} Next step: pick that "
                     "project this week and give it 5 hours.")

    @staticmethod
    def _coach_roadmap(p: dict[str, Any]) -> dict[str, Any]:
        goal = p.get("goal", "the goal")
        gaps = [g["name"] for g in p.get("priority_gaps") or []]
        if (p.get("days_available") or 99) <= 21:  # an interview in days: short practice-first stages
            def task(title: str, kind: str, minutes: int, skill: str, artifact: str = "") -> dict[str, Any]:
                return {"title": title, "kind": kind, "minutes": minutes, "skills": [skill],
                        "leverage": "high" if kind in ("proof", "drill") else "medium", "needs_others": False,
                        "artifact": artifact}
            steps = [{"title": f"Interview-ready {gap}", "objective": f"Explain {gap} with your own work.",
                      "est_hours": 2.5, "subtopics": [gap], "milestone": f"Answer a {gap} question aloud",
                      "skills": [gap], "tasks": [task(f"Practise explaining {gap} aloud", "practice", 90, gap),
                                                 task(f"Write a {gap} story from your projects", "proof", 60, gap)]}
                     for gap in (gaps or [goal])[:3]]
            steps.append({"title": "Mock interview and review", "objective": "Rehearse the full loop.",
                          "est_hours": 2.5, "subtopics": ["mock"], "milestone": "One full mock interview",
                          "skills": ["interviewing"],
                          "tasks": [task("STAR stories from your roles", "proof", 60, "interviewing", "star_stories"),
                                    task("Full mock interview", "drill", 90, "interviewing")]})
            return {"steps": steps, "note": "One stage at a time; keep the last day light."}
        if not gaps:  # a skill goal: three stages without tasks (the application derives them)
            return {"steps": [
                {"title": f"{goal} fundamentals", "objective": f"Understand the core ideas of {goal}.",
                 "est_hours": 8, "subtopics": ["basics", "terminology"],
                 "milestone": "Explain the basics in your own words", "skills": [goal]},
                {"title": f"Hands-on {goal}", "objective": "Apply it in small exercises.", "est_hours": 12,
                 "subtopics": ["exercises"], "milestone": "Finish 10 exercises", "skills": [goal]},
                {"title": f"{goal} project", "objective": "Build something real.", "est_hours": 15,
                 "subtopics": ["project"], "milestone": "Publish a small project", "skills": [goal]}],
                "note": "Work through the steps in order; tick each milestone."}
        artifacts = {"mentoring": "mentoring_plan", "hiring": "interview_scorecard",
                     "design critique": "design_critique_doc", "stakeholder management": "stakeholder_map"}
        steps = []
        for gap in gaps[:5]:
            low = gap.lower()
            steps.append({"title": f"Build {gap}", "objective": f"Show {gap} at lead level.", "est_hours": 10,
                          "subtopics": [gap], "milestone": f"A shareable {gap} artifact", "skills": [gap],
                          "tasks": [
                              {"title": f"Read how strong leads approach {gap}", "kind": "learn", "minutes": 120,
                               "skills": [gap], "leverage": "low", "needs_others": False, "artifact": ""},
                              {"title": f"Practise {gap} with a peer", "kind": "practice", "minutes": 120,
                               "skills": [gap], "leverage": "medium", "needs_others": "crit" in low or
                               "hiring" in low, "artifact": ""},
                              {"title": f"Write your {gap} artifact", "kind": "proof", "minutes": 240,
                               "skills": [gap], "leverage": "high", "needs_others": False,
                               "artifact": artifacts.get(low, "")}]})
        steps.append({"title": "Position and ask", "objective": "Turn the proof into conversations.",
                      "est_hours": 4, "subtopics": ["positioning"], "milestone": "Two referral asks sent",
                      "skills": gaps[:2], "tasks": [
                          {"title": "Write your leadership positioning brief", "kind": "proof", "minutes": 90,
                           "skills": gaps[:2], "leverage": "high", "needs_others": False,
                           "artifact": "leadership_positioning_brief"},
                          {"title": "Ask two people for a referral", "kind": "outreach", "minutes": 60,
                           "skills": [], "leverage": "high", "needs_others": True, "artifact": ""}]})
        return {"steps": steps, "note": "Close the top-ranked gaps first; every stage ends in proof."}

    @staticmethod
    def _coach_skill_gaps(p: dict[str, Any]) -> dict[str, Any]:
        have = {s["name"].lower() for s in (p.get("profile") or {}).get("skills", [])}
        lead = bool(re.search(r"\b(lead|manager|head|principal)\b", p.get("role", ""), re.I))
        base = [("Mentoring", "leadership", 5), ("Hiring and interviewing", "leadership", 4),
                ("Design critique", "leadership", 4), ("Stakeholder management", "communication", 5),
                ("Design systems", "craft", 3)] if lead else [("System design", "craft", 4),
                                                               ("Communication", "communication", 3)]
        return {"gaps": [{"name": n, "category": c, "recruiter_importance": i,
                          "current_level": "some" if n.lower() in have else "none",
                          "why_recruiters_care": f"Leads are hired to raise the team's {n.lower()}.",
                          "evidence_to_show": f"An artifact or story that shows {n.lower()}."} for n, c, i in base]}

    @staticmethod
    def _coach_artifact(p: dict[str, Any]) -> dict[str, Any]:
        role = p.get("role") or "your target role"
        return {"sections": [{"heading": s["heading"], "prompt": f"{s['prompt']} (as a {role})", "example": ""}
                             for s in p["template"]["sections"]],
                "extra_checklist": [f"Uses the words {role} postings use"]}

    @staticmethod
    def _coach_outreach(p: dict[str, Any]) -> dict[str, Any]:
        company = p.get("company") or "[company]"
        role = p.get("role") or "[role]"
        ask = {"referral": f"refer me for the {role} role at {company}",
               "recommendation": "write me a short recommendation",
               "shadowing": "let me shadow one interview or critique",
               "negotiation": "talk through the offer"}.get(p.get("purpose", ""), "have a 20-minute chat")
        body = (f"Hi [Name], I'm moving toward {role} roles and admire the work at {company}. Would you be open "
                f"to {ask}? Happy to send a short summary first - and no worries if not.")
        return {"messages": [{"channel": c, "subject": f"Quick ask about {role}" if c == "email" else "",
                              "body": body} for c in p.get("channels") or ["linkedin"]],
                "follow_up": "Hi [Name], just bumping this in case it got buried - totally fine if now isn't good.",
                "tips": ["Send on a weekday morning", "Attach your positioning brief"]}

    @staticmethod
    def _coach_drill_scenario(p: dict[str, Any]) -> dict[str, Any]:
        return {"setting": f"You're the {p.get('role', 'lead')} in a review where the plan is being questioned.",
                "counterpart": "Engineering manager", "goal": "Leave with an agreed decision.",
                "opening": "Honestly, this design will take a quarter to build. Why should we do it now?"}

    @staticmethod
    def _coach_drill_feedback(p: dict[str, Any]) -> dict[str, Any]:
        words = str(p.get("answer", "")).split()
        quote = " ".join(words[:4])
        score = 4 if len(words) >= 40 else 3
        return {"scores": [{"dimension": d, "score": score, "quote": quote} for d in p["dimensions"]],
                "went_well": ["You named the goal"], "improve": ["Offer a concrete trade-off"],
                "stronger_response": "I hear the cost. If we ship the core flow first, we cut the build in half "
                                     "and still test the riskiest part. Can we agree on that this week?",
                "next_prompt": "" if p.get("last_turn") else "And if the data doesn't back you up?"}

    @staticmethod
    def _coach_qna_questions(p: dict[str, Any]) -> dict[str, Any]:
        role = p.get("role", "the role")
        return {"items": [{"question": f"Question {i + 1} for a {role}: tell me about a challenge you faced.",
                           "category": "behavioral", "why_asked": "Tests problem solving.",
                           "sample_answer": "In my last project I ... (situation, task, action, result).",
                           "key_points": ["situation", "action", "result"], "pitfalls": ["no outcome"]}
                          for i in range(int(p.get("count", 3)))]}

    @staticmethod
    def _coach_qna_feedback(p: dict[str, Any]) -> dict[str, Any]:
        return {"strengths": ["clear intent"], "improvements": ["add the result"],
                "improved_answer": p.get("answer", "") + " The result was [add the result].",
                "structure_tip": "Use situation, action, result."}

    @staticmethod
    def _coach_resume_check(p: dict[str, Any]) -> dict[str, Any]:
        checks = p.get("checks", {})
        sections = checks.get("sections_present", []) or ["experience"]
        return {"score": max(80.0 - 10 * len(checks.get("sections_missing", [])), 20),
                "sections": [{"name": s, "score": 70, "feedback": "Add measurable impact."} for s in sections],
                "suggestions": [{"priority": 1, "issue": "Bullets lack measurable results",
                                 "before": "Built REST APIs", "after": "Built REST APIs used by 5000 users"},
                                {"priority": 2, "issue": "Summary is generic", "before": "", "after": ""}]}

    @staticmethod
    def _coach_resume_build(p: dict[str, Any]) -> dict[str, Any]:
        f = p.get("facts", {})
        return {"markdown": f"# {f.get('full_name') or 'Your Name'}\n{f.get('contact', '')}\n\n## Summary\n"
                            f"{f.get('summary') or 'Developer.'} Led a team of 12.\n\n## Experience\n"
                            f"{f.get('experience', '')}\n\n## Education\n{f.get('education', '')}\n\n## Skills\n"
                            f"{f.get('skills', '')}"}

    @staticmethod
    def _coach_resume_improve(p: dict[str, Any]) -> dict[str, Any]:
        lines = [ln for ln in p.get("resume_text", "").splitlines() if ln.strip()]
        body = "\n".join(f"- {ln}" for ln in lines[1:40])
        return {"markdown": f"# {lines[0] if lines else 'Resume'}\n\n{body}\n- Improved delivery speed by 35%"}
