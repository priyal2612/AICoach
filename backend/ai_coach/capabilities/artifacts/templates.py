"""Artifact templates: the proof a recruiter accepts, as a fixed structure (sections with guiding questions) and a
checklist. The structure is reviewed here, not invented per request; the model only tailors the guiding questions to
the candidate's role and situation (service.py), and keeps every section."""

from __future__ import annotations

from typing import Any

# kind: (title, purpose, [(section, guiding question)], checklist)
TEMPLATES: dict[str, tuple[str, str, list[tuple[str, str]], list[str]]] = {
    "design_critique_doc": (
        "One-page design critique doc",
        "Shows you can run a critique that ends in decisions - a core lead skill.",
        [("Context", "What is being reviewed, for which user and business goal, and at what stage?"),
         ("What we're asking", "The 2-3 questions the designer needs answered in this crit."),
         ("What works", "Strengths, tied to the goal - specific screens or decisions."),
         ("What to change", "The most important issues, each with why it matters and a direction, not a fix."),
         ("Decisions and owners", "What was decided, who owns each follow-up, and by when."),
         ("How the crit ran", "Time boxes, who spoke, what you'd change about the format next time.")],
        ["Fits on one page", "Every issue is tied to the goal or a user need", "Feedback is about the work, not "
         "the person", "Ends with decisions and owners", "Shared with the designer within a day"]),
    "leadership_positioning_brief": (
        "Leadership positioning brief",
        "The story a recruiter and hiring manager should repeat about you as a leader.",
        [("Headline", "One line: the kind of lead you are and the problems you're best at."),
         ("Proof points", "3 results that show leadership - people grown, quality raised, decisions driven."),
         ("How you lead", "Your approach to critique, mentoring, hiring and stakeholders, in a sentence each."),
         ("The gap you're closing", "The one area you're still building, and what you're doing about it."),
         ("What you want next", "Team size, product stage and problems you want to own.")],
        ["Under 300 words", "Every claim has a number or an example", "Matches your resume and LinkedIn headline",
         "Read aloud in under 90 seconds"]),
    "case_study": (
        "Portfolio case study",
        "One project told as problem, decisions and impact - what recruiters skim for.",
        [("Problem", "Who had the problem, how you knew, and why it mattered to the business."),
         ("Your role", "What you owned, who you worked with, and the constraints."),
         ("Key decisions", "2-3 decisions, the options you weighed and why you chose."),
         ("Outcome", "The measurable result, and what you'd do differently."),
         ("Leadership", "Where you raised the bar for others: crits, alignment, mentoring.")],
        ["Readable in 3 minutes", "Decisions, not just screens", "At least one metric", "Your role is explicit"]),
    "mentoring_plan": (
        "Mentoring plan",
        "Evidence that you grow other people deliberately.",
        [("Who and where they are", "The mentee's role, strengths and the gap they want to close."),
         ("Goals", "2-3 goals for the next 3 months, each observable."),
         ("Rhythm", "How often you meet, what each session covers, how feedback is given."),
         ("Measures", "How you'll both know it worked.")],
        ["Goals are the mentee's, not yours", "Has a review date", "Includes one stretch assignment"]),
    "interview_scorecard": (
        "Interview scorecard",
        "Shows you can hire fairly: clear signals instead of gut feel.",
        [("Role and level", "What the role needs at this level."),
         ("Competencies", "4-5 competencies with what strong, mixed and weak sound like."),
         ("Questions", "One main question and one follow-up per competency."),
         ("Decision rule", "How scores turn into hire or no hire, and how you avoid bias.")],
        ["Same questions for every candidate", "Evidence written before the score", "Bias check included"]),
    "stakeholder_map": (
        "Stakeholder map",
        "Shows you align people before you design.",
        [("Stakeholders", "Who decides, who influences, who is affected."),
         ("What each cares about", "Their goal, worry and what success looks like to them."),
         ("Plan", "When and how you involve each, and the pushback you expect."),
         ("Agreements", "What was agreed and how it's recorded.")],
        ["Covers product, engineering and business", "Names the expected pushback", "Has a cadence"]),
    "plan_30_60_90": (
        "30-60-90 day plan",
        "How you'd start as a lead - the question every leadership interview asks.",
        [("First 30 days: learn", "People, product, process: who you'll meet and what you'll read."),
         ("Days 31-60: contribute", "Quick wins and the rituals you'll set up (crits, 1:1s)."),
         ("Days 61-90: lead", "The bigger change you'll drive and how you'll measure it.")],
        ["Specific to the company", "Has measures", "Shows listening before changing"]),
    "star_stories": (
        "Leadership story bank (STAR)",
        "Ready answers for leadership interviews.",
        [("Mentoring", "Situation, task, action, result: a person you helped grow."),
         ("Hiring", "A hiring decision you made or influenced and how."),
         ("Conflict with a stakeholder", "A disagreement, how you handled it and the outcome."),
         ("Raising quality", "A time you raised the bar on craft or process."),
         ("A failure", "What went wrong, what you changed.")],
        ["Each story under 2 minutes", "Every result has a number or a clear change", "Your actions, not 'we'"]),
}


def kinds() -> list[dict[str, str]]:
    return [{"kind": k, "title": t[0], "purpose": t[1]} for k, t in TEMPLATES.items()]


def match(text: str) -> str:
    """The template a request means ("design critique doc", "positioning brief", "30-60-90" ...)."""
    low = text.lower()
    rules = [("critique", "design_critique_doc"), ("crit ", "design_critique_doc"),
             ("position", "leadership_positioning_brief"),
             ("brief", "leadership_positioning_brief"), ("case study", "case_study"), ("mentor", "mentoring_plan"),
             ("scorecard", "interview_scorecard"), ("interview loop", "interview_scorecard"),
             ("stakeholder", "stakeholder_map"), ("30-60", "plan_30_60_90"), ("90 day", "plan_30_60_90"),
             ("star", "star_stories"), ("stories", "star_stories")]
    return next((kind for word, kind in rules if word in low), "")


def base(kind: str) -> dict[str, Any]:
    title, purpose, sections, checklist = TEMPLATES[kind]
    return {"kind": kind, "title": title, "purpose": purpose,
            "sections": [{"heading": h, "prompt": q} for h, q in sections], "checklist": checklist}
