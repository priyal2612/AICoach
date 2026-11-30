"""Offline, deterministic AI provider for the coach's tasks (tests, and local runs without an API key).

It implements the gateway's Provider protocol - complete(ChatRequest) -> ChatResult - so it plugs in where LiteLLM
does: standalone through settings.KNXT_AI_FAKE_PROVIDER, in KonnectNXT tests via
knxt.ai.providers.set_provider(CoachFakeProvider()). It reads the task input back out of the wrapped data block,
builds a plausible answer for the task and returns it as JSON, which the gateway validates like a real answer.

For the agent tasks, keyword rules stand in for the model's understanding: it emits tool calls (AgentStep), then
writes a reply from the tool results that come back in the next round's input.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from typing import TYPE_CHECKING, Any

from coach import skills
from coach.platform import on_knxt

if TYPE_CHECKING or not on_knxt():
    from standalone.ai.providers.base import ChatRequest, ChatResult, StreamPiece, Transcription, Usage
else:
    from knxt.ai.providers.base import ChatRequest, ChatResult, StreamPiece, Transcription, Usage

DATA_BLOCK = re.compile(r"<(data-[0-9a-f]{16})>\n(.*)\n</\1>", re.S)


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

    def transcribe(self, model: str, audio: bytes, language: str | None) -> Transcription:
        return Transcription(text=self.ANSWER, language=language or "en-IN")

    def synthesize(self, model: str, text: str, language: str, voice: str | None, sample_rate: int = 8000) -> bytes:
        return b""  # no voice offline: the UI falls back to the browser's

    def translate(self, model: str, text: str, source: str, target: str, voice: str | None) -> str:
        return text


class CoachFakeProvider:
    name = "fake"
    speech = FakeSpeech()

    RULES = [
        ("interview", r"\bmock interview\b|\binterview me\b|\bpractice interview\b"),
        ("fit", r"\b(suit|fit)\b.{0,40}\b(job|role|position|jd|me)\b|\bshould i apply\b"),
        ("resume_modify", r"\b(modify|rewrite|tailor|improve|update|rebuild|build|edit|fix)\b.{0,30}\b(resume|cv)\b"),
        ("resume", r"\b(resume|cv)\b"),
        ("roadmap", r"\broadmap\b|\bstudy plan\b|\blearning path\b|\bi want to learn\b"),
        ("practice", r"\bquiz\b|\bpractice questions?\b|\bgive me .{0,30}questions\b|\btest me\b"),
    ]
    CLARIFY = {
        "roadmap": "Which skill or role should the roadmap be for? Tell me your weekly hours and level too.",
        "practice": "Which topic should I quiz you on, and at what level?",
        "interview": "Which role is the mock interview for?",
        "fit": "Paste the job description (or name the job) and I will check how well it suits you.",
    }
    STOP = re.compile(r"^\s*(finish|end|stop|quit|done)\b.{0,25}$|\b(end|stop|finish|quit)\b.{0,15}\binterview\b",
                      re.I)

    # ---- Provider protocol
    def complete(self, request: ChatRequest) -> ChatResult:
        p = task_input(request)
        task = request.task.removeprefix("coach_")
        if task == "supervisor":
            out: Any = self._supervisor(p)
        elif task == "single" or task.startswith("agent_"):  # specialists behave like the single agent, by tools
            out = self._coach(p)
        else:
            out = getattr(self, f"_{task}")(p)
        text = json.dumps(out)
        return ChatResult(content=text, finish_reason="stop",
                          usage=Usage(input_tokens=sum(len(m["content"]) for m in request.messages) // 4,
                                      output_tokens=len(text) // 4))

    def stream(self, request: ChatRequest) -> Iterator[StreamPiece]:
        words = ["Thanks", "for", "asking.", "Here", "is", "what", "I", "would", "do", "next."]
        return iter([StreamPiece(text=w + " ") for w in words] + [StreamPiece(finish_reason="stop")])

    # ---- agents
    def _supervisor(self, p: dict[str, Any]) -> dict[str, Any]:
        """Fake orchestrator: delegates to the specialist that owns the tool the single agent would have used."""
        from coach.toolspecs import TOOL_TO_AGENT

        if p.get("tool_results"):  # specialist reports came back: merge them into the reply
            reports = [r["result"].get("report") or ("Sorry: " + r["result"].get("error", "something went wrong"))
                       for r in p["tool_results"]]
            return _step("\n\n".join(reports))
        step = self._coach(p)
        if not step["tool_calls"]:
            return step
        agent = TOOL_TO_AGENT.get(step["tool_calls"][0]["name"], "career_advisor")
        return _step(calls=[(f"ask_{agent}", {"task": p.get("candidate_message", "")})])

    def _coach(self, p: dict[str, Any]) -> dict[str, Any]:
        if p.get("tool_results"):  # tool results came back: write the reply
            return _step("\n\n".join(self._describe(r["result"]) for r in p["tool_results"]))
        text = p.get("candidate_message", "")
        if p.get("interview_in_progress"):
            return _step(calls=[("finish_interview" if self.STOP.search(text) else "submit_interview_answer", {})])
        prev = next((m["content"] for m in reversed(p.get("conversation", [])) if m["role"] == "assistant"), "")
        pending = next((f for f, q in self.CLARIFY.items() if prev.startswith(q[:20])), None)
        clicked = re.search(r"'(\w+)' button", p.get("candidate_clicked", ""))
        head = text[:300] + " " + text[-300:]
        feature = clicked.group(1) if clicked else next((f for f, rx in self.RULES if re.search(rx, head, re.I)), None)
        topics = skills.find_skills(text)
        short = text.strip(" .!?") if 0 < len(text.split()) <= 8 else None
        follow = False
        if not feature and pending:
            ok = (len(text) >= 40 and bool(topics)) if pending == "fit" else bool(topics or short)
            feature, follow = (pending, True) if ok else (None, False)
        hrs = re.search(r"(\d+)\s*(?:hours|hrs|h)\b", text, re.I)
        lvl = next((x for x in ("beginner", "intermediate", "advanced") if x in text.lower()), None)
        g = re.search(r"(?:learn|study)\s+([A-Za-z][A-Za-z .+#-]{1,40}?)(?:\s+(?:in|with|for)\b|[.,?!]|$)", text, re.I)
        topic = topics[0] if topics else (short if follow else (g.group(1).strip() if g else None))

        if feature in ("roadmap", "practice"):
            if not topic:
                return _step(self.CLARIFY[feature])
            if feature == "roadmap":
                return _step(calls=[("create_roadmap", {"topic": topic, **({"level": lvl} if lvl else {}),
                                                        **({"hours_per_week": int(hrs.group(1))} if hrs else {})})])
            return _step(calls=[("generate_practice", {"topic": topic, "level": lvl or "beginner"})])
        if feature == "interview":
            r = re.search(r"interview for (?:an? |the )?([\w .+#-]{2,40}?)(?:\s+(?:role|position)\b|[.,?!]|$)", text,
                          re.I)
            role = r.group(1).strip() if r else (short if follow else p.get("snapshot", {}).get("target_role"))
            if not role:
                return _step(self.CLARIFY["interview"])
            return _step(calls=[("start_mock_interview", {"role": role, "use_pasted_jd": len(text) > 300})])
        if feature == "fit":
            looks_like_jd = len(text) >= 200 or (len(text) >= 60 and len(topics) >= 2)
            if p.get("selected_job_id") or looks_like_jd or follow:
                job = {"job_id": p["selected_job_id"]} if p.get("selected_job_id") else {}
                return _step(calls=[("check_job_fit", {"use_pasted_jd": True, **job})])
            return _step(self.CLARIFY["fit"])
        if feature == "resume_modify":
            return _step(calls=[("modify_resume", {"instructions": text})])
        if feature == "resume":
            return _step(calls=[("review_resume", {"use_pasted_resume": len(text.split()) > 80})])
        if len(text.split()) < 3:
            return _step("Could you tell me a bit more about what you need?")
        return _step(self._guidance(p))

    @staticmethod
    def _describe(d: dict[str, Any]) -> str:
        if "error" in d:
            return "Sorry: " + d["error"]
        if d.get("finished"):
            return f"That's the end of the interview. Overall score: {d['scorecard']['overall']:.0f}/100 (estimate)."
        if "next_question" in d:
            fb = d.get("feedback")
            return (f"Feedback: {fb['score']:.0f}/100.\n\n" if fb else "") + \
                f"**Question {d['question_number']}:** {d['next_question']}"
        if "question" in d:
            return f"Starting your mock interview for **{d['role']}**.\n\n**Question 1:** {d['question']}"
        if "words" in d and d.get("done"):
            return f"I've rewritten your resume for {d.get('target_role') or 'your target role'}. Download it below."
        if "steps" in d:
            return f"Here is your {d['topic']} roadmap ({len(d['steps'])} steps)."
        if "count" in d:
            return f"Here are {d['count']} {d['topic']} questions."
        if "verdict" in d:
            return f"Verdict: **{d['verdict']}** (estimated fit {d['score']}/100)."
        if "status" in d:
            return "I'm reviewing your resume now; the report appears below."
        return "Done."

    # ---- feature tasks
    @staticmethod
    def _words(s: str) -> list[str]:
        return re.findall(r"[a-z0-9+#.]{3,}", (s or "").lower())

    def _roadmap(self, p: dict[str, Any]) -> dict[str, Any]:
        topic, level = p["topic"], p.get("level") or "beginner"
        known = {s["name"].lower(): s.get("level", "") for s in p.get("snapshot", {}).get("skills", [])}
        related = ((p.get("skill_matches") or [{}])[0] or {}).get("related", [])[:3]
        mult = {"beginner": 1.0, "intermediate": 0.8, "advanced": 0.6}.get(level, 1.0)
        t = topic.title()
        steps = [
            ("Foundations of " + t, "Understand the core syntax and ideas of " + t, 8, ["basics", "tooling"],
             "A small command-line tool"),
            ("Core concepts", f"Work confidently with the main building blocks of {t}", 14,
             ["data handling", "functions/modules", *related[:1]], "A mini project using real data"),
            ("Hands-on practice", f"Solve graded problems in {t} to build speed", 12, ["exercises", "debugging"],
             "20 solved exercises"),
            ("Checkpoint project", f"Ship an end-to-end project showing {t}", 20, related[:2] or ["project structure"],
             f"A portfolio-ready {t} project"),
            ("Interview and job readiness", f"Be able to explain and apply {t} in an interview", 8,
             ["common questions", "mock interview"], "Record yourself answering 10 questions"),
        ]
        out = []
        for i, (title, obj, hrs, subs, proj) in enumerate(steps, 1):
            out.append({"title": title, "objective": obj, "est_hours": round(hrs * mult, 1), "subtopics": subs,
                        "checkpoint_project": proj, "prerequisites": [i - 1] if i > 1 else [],
                        "skipped": i == 1 and known.get(topic.lower()) == "advanced"})
        return {"topic": topic, "level": level, "steps": out}

    def _resource_rank(self, p: dict[str, Any]) -> dict[str, Any]:
        return {"steps": [{"step": s["step"], "items": [
            {"catalog_id": c["id"], "why": f"Fits a {c.get('level', '')} learner; {c.get('est_hours', 0)}h, "
                                           f"{c.get('cost', '')}"}
            for c in s["candidates"][:3]]} for s in p["steps"]]}

    def _questions(self, p: dict[str, Any]) -> dict[str, Any]:
        topic, diff, n = p["topic"], p.get("difficulty", "beginner"), int(p.get("n", 5))
        t = topic.title()
        bank = [
            {"type": "mcq", "difficulty": diff, "question": f"Which statement best describes a core idea of {t}?",
             "options": [f"{t} is only used for styling", f"{t} is a general tool with defined core concepts",
                         "It cannot be used professionally", "It has no ecosystem"],
             "answer_key": f"{t} is a general tool with defined core concepts", "rubric": "Exact option"},
            {"type": "short", "difficulty": diff, "question": f"Explain in two sentences why you would choose {t} for a "
             "project.", "options": [],
             "answer_key": f"{topic} fits when the project needs its ecosystem libraries productivity and community "
                           "support", "rubric": "Mentions ecosystem, productivity, fit to the project"},
            {"type": "scenario", "difficulty": diff,
             "question": f"A teammate's {t} code is slow. What are the first three things you check?", "options": [],
             "answer_key": "profile measure bottleneck algorithm complexity data structures io",
             "rubric": "Measures before optimising; looks at complexity and I/O"},
            {"type": "coding", "difficulty": diff, "question": f"Describe how you would write a function in {t} that "
             "removes duplicates from a list while keeping order.", "options": [],
             "answer_key": "iterate keep a seen set append only unseen preserve order",
             "rubric": "Uses a seen set; preserves order"},
            {"type": "short", "difficulty": diff,
             "question": f"What is one common mistake beginners make in {t} and how do you avoid it?", "options": [],
             "answer_key": "mistake avoid practice testing reading errors debugging",
             "rubric": "Names a real mistake and a prevention"},
        ]
        return {"questions": [bank[i % len(bank)] for i in range(n)]}

    def _grade(self, p: dict[str, Any]) -> dict[str, Any]:
        key, ans = set(self._words(p["answer_key"])), set(self._words(p["answer"]))
        ratio = len(key & ans) / max(1, len(key))
        return {"score": round(min(100, ratio * 130), 1),
                "what_was_right": "Covers: " + ", ".join(sorted(key & ans)[:5]) if key & ans else "",
                "what_was_missing": "Missing: " + ", ".join(sorted(key - ans)[:5]) if key - ans else "",
                "hint": "Re-read the rubric and add the missing points."}

    def _interview_step(self, p: dict[str, Any]) -> dict[str, Any]:
        n, last, role = len(p.get("transcript", [])), p.get("last_answer"), p.get("role", "the role")
        bank = [f"Tell me about a project that best shows you are ready for a {role} position.",
                "Describe a hard technical problem you solved. What was your approach?",
                "How do you structure and test your work before shipping?",
                "Tell me about a time you disagreed with a teammate. What happened?",
                "Where do you want to grow in the next year, and why does this role fit?",
                "How would you debug a production issue you have never seen before?"]
        fb, followup, nq = None, False, None
        if last is not None:
            words = len(last.split())
            fb = {"score": min(95, 35 + words * 3), "strengths": ["Clear attempt"] if words > 10 else [],
                  "gaps": ["Add a concrete example and a measurable result"] if words < 25 else []}
        if not p.get("final"):
            if last is not None and len(last.split()) < 12:
                nq, followup = "Could you go deeper with one concrete example?", True
            else:
                nq = bank[n % len(bank)]
        return {"feedback": fb, "next_question": nq, "is_followup": followup}

    def _scorecard(self, p: dict[str, Any]) -> dict[str, Any]:
        scores = [s for s in p.get("turn_scores", []) if s is not None] or [0]
        avg = round(sum(scores) / len(scores), 1)
        return {"dimensions": {"technical_depth": avg, "communication": avg, "structure": max(0, avg - 5),
                               "role_fit": avg},
                "overall": avg, "strengths": ["Willingness to attempt every question"],
                "fixes": ["Use concrete examples with numbers", "Structure answers: context, action, result"],
                "practice_topics": p.get("topics", [])[:3]}

    def _jd_parse(self, p: dict[str, Any]) -> dict[str, Any]:
        text = p.get("jd_text", "")
        found = skills.find_skills(text)
        cut = max(1, round(len(found) * 0.7)) if found else 0
        yrs = re.search(r"(\d+)\+?\s*(?:years|yrs)", text, re.I)
        return {"role": (text.strip().splitlines() or [""])[0][:80], "must_have": found[:cut],
                "nice_to_have": found[cut:], "min_years": float(yrs.group(1)) if yrs else 0.0, "education": "",
                "location": ""}

    def _fit(self, p: dict[str, Any]) -> dict[str, Any]:
        d = p["deterministic"]
        return {"verdict": "possible", "score": d["score"],
                "matched": [{"item": m["skill"], "evidence": m["evidence"]} for m in d["matched"]],
                "gaps": [{"item": g, "evidence": f"JD requires {g}; not found in profile"} for g in d["missing"]],
                "risks": ["Experience below requested years"] if d["years_gap"] > 0 else [],
                "advice": "Estimate only. Close the listed gaps, then re-check; a roadmap can be built for them."}

    def _resume_modify(self, p: dict[str, Any]) -> dict[str, Any]:
        snap = p.get("snapshot", {})
        skills_ = ", ".join(s["name"] for s in snap.get("skills", [])) or "[add skills]"
        role = p.get("target_role") or "Professional"
        return {"markdown": f"# Candidate\n{role}\n\n## Summary\nExperienced professional targeting "
                            f"{p.get('target_role') or 'a new role'}.\n\n## Skills\n{skills_}\n\n"
                            "## Experience\n- Delivered results [add %]\n"}

    def _resume_review(self, p: dict[str, Any]) -> dict[str, Any]:
        c = p["checks"]
        score = (35 + min(25, c["word_count"] // 20) + 10 * len(c["sections_present"]) // 2
                 + int(20 * c.get("keyword_coverage", 0.5)))
        lines = [line for line in p["resume_text"].splitlines() if len(line.split()) > 5][:3]
        return {"score": min(95, score),
                "sections": [{"name": s, "score": 70, "feedback": f"{s.title()} section present; tighten and "
                              "quantify."} for s in c["sections_present"]],
                "fixes": [{"priority": i + 1, "section": "experience", "issue": "Bullet lacks a measurable result",
                           "before": line, "after": line.rstrip(".") + " [add a measurable result, e.g. % improvement "
                                                                       "or time saved]"}
                          for i, line in enumerate(lines)]}

    def _summary(self, p: dict[str, Any]) -> dict[str, Any]:
        user_msgs = [m for m in p.get("recent", []) if m["role"] == "user"]
        text = " | ".join(m["content"][:80] for m in user_msgs[-3:])
        cands = []
        for m in user_msgs:
            g = re.search(r"i want to (?:become|learn|be) (?:an? )?([\w\s.+#-]{3,40}?)(?:[.,!?]|$)", m["content"], re.I)
            if g:
                cands.append({"kind": "goal", "text": "Wants to " + g.group(0)[10:].strip(" .,!?"), "confidence": 0.7})
        return {"summary": ("Discussed: " + text)[:600], "memory_candidates": cands[:3]}

    @staticmethod
    def _guidance(p: dict[str, Any]) -> str:
        snap = p.get("snapshot", {})
        role = snap.get("target_role") or snap.get("current_role") or "your career"
        return (f"Thanks for asking. Based on your profile ({snap.get('headline') or 'no headline yet'}) and your "
                f"focus on {role}, here is where I would start.\n\n1. Pick one target role and list its top 5 skills.\n"
                "2. Compare them with your skills to find the biggest gap.\n3. Let me build a roadmap for that gap, "
                "or check a specific job for you.")
