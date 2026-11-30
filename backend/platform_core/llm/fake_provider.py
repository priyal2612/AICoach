"""Offline, deterministic AI provider (tests, and local runs without an API key).

It implements the gateway's Provider protocol - complete(ChatRequest) -> ChatResult - so it plugs in where LiteLLM
does (settings.KNXT_AI_FAKE_PROVIDER; in knxt: knxt.ai.providers.set_provider(FakeProvider())). It reads the task
input back out of the wrapped data block and answers each task with a plausible, schema-valid output that the
gateway validates like a real one. Keyword rules stand in for the model's understanding.
"""

from __future__ import annotations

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
                          sample_rate: int = 24000) -> Iterator[bytes]:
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

    # ---- AI Interview ---------------------------------------------------------------------------------------------
    @staticmethod
    def _interview_plan(p: dict[str, Any]) -> dict[str, Any]:
        role = p.get("role", "the role")
        base = [("your background and a project you are proud of", "behavioral"),
                (f"the core technical skills for {role}", "technical"),
                ("a hard problem you solved and how", "situational"),
                (f"designing a feature as a {role}", "technical"),
                ("working with a difficult teammate", "behavioral"),
                ("testing and quality", "technical"), ("learning a new tool quickly", "behavioral"),
                ("performance under load", "technical"), ("a mistake you learned from", "behavioral"),
                ("prioritising competing work", "situational"), ("debugging production issues", "technical"),
                ("your goals for the next two years", "behavioral")]
        n = int(p.get("question_limit", 5))
        return {"topics": [{"title": t, "kind": k} for t, k in base[:n]]}

    @staticmethod
    def _interview_question(p: dict[str, Any]) -> dict[str, Any]:
        topic = (p.get("topic") or {}).get("title", "your experience")
        reaction = "Thanks, that helps." if p.get("last_answer") else ""
        return {"question": f"Tell me about {topic}.", "reaction": reaction}

    @staticmethod
    def _interview_evaluate(p: dict[str, Any]) -> dict[str, Any]:
        answer = p.get("answer", "")
        words = len(answer.split())
        has_numbers = bool(re.search(r"\d", answer))
        score = min(95.0, 35.0 + words * 1.5 + (15 if has_numbers else 0))
        vague = words < 12
        return {"score": round(score, 1), "summary": "Specific and structured." if not vague else "Too brief to judge.",
                "strengths": ["concrete example"] if has_numbers else [],
                "gaps": [] if has_numbers else ["add measurable results"],
                "relevance": "off_topic" if re.search(r"\b(joke|lol|haha|banana)\b", answer.lower())
                else "background" if re.search(r"\b(tv|someone else)\b", answer.lower()) else "relevant",
                "next_move": "follow_up" if vague else "next",
                "follow_up_question": "Could you give a concrete example?" if vague else "",
                "reaction": "Thanks for walking me through that."}

    @staticmethod
    def _interview_turn(p: dict[str, Any]) -> dict[str, Any]:
        said = str(p.get("transcript_so_far", "")).strip().lower()
        if re.search(r"\b(repeat|rephrase|what do you mean|dobara)\b", said):
            return {"state": "clarify", "say": "Sure. " + str(p.get("question", ""))}
        if re.search(r"\b(let me think|one second|a moment|ek minute)\b", said):
            return {"state": "need_time", "say": "Sure, take your time."}
        if re.search(r"\b(tv|someone else|background)\b", said):
            return {"state": "background", "say": ""}
        if re.search(r"\b(and|so|because|but)[.,]?$", said):
            return {"state": "incomplete", "say": ""}
        return {"state": "complete", "say": ""}

    @staticmethod
    def _interview_mcq_generate(p: dict[str, Any]) -> dict[str, Any]:
        topic, level = p.get("topic", "general"), p.get("difficulty", "medium")
        start = len(p.get("exclude", []))
        return {"items": [{"question": f"[{topic}] sample question {start + i + 1}?",
                           "options": ["Option A", "Option B", "Option C", "Option D"], "correct_index": i % 4,
                           "explanation": "Generated offline for testing.", "difficulty": level}
                          for i in range(int(p.get("count", 3)))]}

    @staticmethod
    def _interview_answer_review(p: dict[str, Any]) -> dict[str, Any]:
        answer = str(p.get("answer", ""))
        words = len(answer.split())
        base = min(90.0, 30.0 + words * 1.5 + (15 if re.search(r"\d", answer) else 0))
        return {"addressed": "fully" if words >= 12 else "partly", "kind": "technical", "correctness": base,
                "depth": base, "reasoning": base - 5, "structure": base, "evidence": base - 10, "clarity": base,
                "key_points_covered": ["described their own work"], "key_points_missed": ["a measurable result"],
                "red_flags": [], "evidence_quote": " ".join(answer.split()[:4]),
                "stronger_answer": "Name the problem, what you did, and the measurable result.",
                "verdict": "Clear and relevant." if words >= 12 else "Too brief to judge well."}

    @staticmethod
    def _interview_report(p: dict[str, Any]) -> dict[str, Any]:
        n = len(p.get("answers", []))
        jd = str(p.get("job_description", "")).strip()
        return {"summary": f"You answered {n} questions for {p.get('role', 'the role')}. Concrete, measurable "
                           "examples are the biggest gain now.",
                "strengths": ["Question 1: engaged with the question"],
                "improvements": ["End experience answers with a measurable result"],
                "practice_topics": [p.get("role", "core skills")],
                "jd_coverage": [{"requirement": "Python", "status": "shown", "evidence": "question 1"},
                                {"requirement": "REST APIs", "status": "partly", "evidence": "mentioned only"}]
                if jd else [],
                "recommendation": "Getting there - more specific examples would make you ready."}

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

    def _coach_route(self, p: dict[str, Any]) -> dict[str, Any]:
        text = p.get("candidate_message", "")
        target = (p.get("profile") or {}).get("target_role", "")
        role = self._role(text) or target
        steps: list[dict[str, Any]] = []

        def add(cap: str, args: dict[str, Any], instruction: str = "") -> None:
            steps.append({"capability": cap, "instruction": instruction, "args_json": json.dumps(args)})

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
            channel = "video" if re.search(r"\bvideo\b", text, re.I) else (
                "voice" if re.search(r"\b(voice|live)\b", text, re.I) else "text")
            mode = "mcq" if re.search(r"\b(mcq|quiz|multiple choice)\b", text, re.I) else "conversational"
            add("interview_launch", {"assessment_mode": mode, "interaction_channel": channel, "role": role,
                                     "purpose": "assessment" if re.search(r"\bassessment\b", text, re.I)
                                     else "practice", "question_limit": 5 if mode == "mcq" else 3})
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
        return _step(f"Given your background in {skills_}, the fastest route to {role} is to close the biggest skill "
                     "gap first, then build one portfolio project that shows it. Next step: pick that project this "
                     "week and give it 5 hours.")

    @staticmethod
    def _coach_roadmap(p: dict[str, Any]) -> dict[str, Any]:
        goal = p.get("goal", "the goal")
        return {"steps": [
            {"title": f"{goal} fundamentals", "objective": f"Understand the core ideas of {goal}.", "est_hours": 8,
             "subtopics": ["basics", "terminology"], "milestone": "Explain the basics in your own words",
             "skills": [goal]},
            {"title": f"Hands-on {goal}", "objective": "Apply it in small exercises.", "est_hours": 12,
             "subtopics": ["exercises"], "milestone": "Finish 10 exercises", "skills": [goal]},
            {"title": f"{goal} project", "objective": "Build something real.", "est_hours": 15,
             "subtopics": ["project"], "milestone": "Publish a small project", "skills": [goal]}],
            "note": "Work through the steps in order; tick each milestone."}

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
