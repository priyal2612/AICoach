"""AI Coach's own records. Interview data is not here: interviews run in the separate AI Interview service, and the
Coach keeps only the ids and join links of the interviews it launched and a short summary of each (InterviewSummary).

    Conversation / Message   the chat, with each reply's cards and trace
    InterviewLaunch          a proposed interview awaiting the candidate's confirmation, then the interview it created
    Roadmap / RoadmapStep    learning roadmaps (links only from the verified CatalogResource list)
    ResumeCheck              a resume evaluation against goals or a job description
    ResumeDraft              a built or improved resume, with its truthfulness check
    InterviewSummary         the summary of an interview the candidate completed (from the service's webhook)
"""

from __future__ import annotations

from django.conf import settings
from django.db import models

from platform_core.errors import BaseModel

USER = settings.AUTH_USER_MODEL


class Conversation(BaseModel):
    user = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="coach_conversations")
    title = models.CharField(max_length=200, blank=True)

    KNXT_PERSONAL_DATA = True


class Message(BaseModel):
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="messages")
    role = models.CharField(max_length=10)  # user | assistant
    content = models.TextField()
    cards = models.JSONField(default=list)
    trace = models.JSONField(default=list)  # which capabilities ran (no prompts, no model output)
    idempotency_key = models.CharField(max_length=120, blank=True)

    KNXT_PERSONAL_DATA = True

    class Meta:
        ordering = ["created_at", "id"]


class InterviewLaunch(BaseModel):
    class Status(models.TextChoices):
        PROPOSED = "proposed"  # waiting for the candidate to confirm the configuration, consents and credits
        LAUNCHED = "launched"
        DECLINED = "declined"
        FAILED = "failed"

    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="launches")
    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name="launches")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PROPOSED)
    config = models.JSONField()  # the proposed InterviewRequest
    thread_id = models.CharField(max_length=120)  # the graph run waiting for the confirmation
    session_id = models.CharField(max_length=64, blank=True, default="")  # the service's interview_id (iv_...)
    join_url = models.URLField(max_length=500, blank=True)  # where the candidate takes the interview
    error = models.CharField(max_length=200, blank=True)


class CatalogResource(BaseModel):
    """Curated learning resources. A roadmap links only to these (never to a model-written URL)."""

    title = models.CharField(max_length=200)
    url = models.URLField(max_length=500, unique=True)
    type = models.CharField(max_length=20)  # course | docs | video | book | practice
    provider = models.CharField(max_length=80)
    cost = models.CharField(max_length=10, default="free")
    level = models.CharField(max_length=12, default="beginner")
    est_hours = models.FloatField(default=1)
    skill_tags = models.CharField(max_length=300)  # ",python,django," for exact tag matches
    verified_at = models.DateTimeField(null=True, blank=True)


class Roadmap(BaseModel):
    user = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="coach_roadmaps")
    goal = models.CharField(max_length=200)  # a skill, role, certification or preparation goal
    goal_type = models.CharField(max_length=16, default="skill")
    current_level = models.CharField(max_length=12, default="beginner")
    hours_per_week = models.IntegerField(default=5)
    target_date = models.DateField(null=True, blank=True)
    total_hours = models.FloatField(default=0)
    weeks = models.IntegerField(default=0)
    feasible = models.BooleanField(default=True)  # does the plan fit before the target date?
    note = models.CharField(max_length=300, blank=True)
    prompt_version = models.CharField(max_length=16, default="v1")
    # the career plan (capabilities/plan): intake answers, when week 1 started, the ranked gaps it targets and the
    # roles its readiness is measured against
    hours_band = models.CharField(max_length=8, blank=True)  # 2-3 | 4-6 | 7+
    readiness = models.CharField(max_length=8, blank=True)  # 3m | 6m | none
    started_on = models.DateField(null=True, blank=True)
    gaps = models.JSONField(default=list)  # [{name, category, priority, weight, ...}] from skill_gaps
    target_roles = models.JSONField(default=list)  # [{title, requirements: [{name, weight}]}]

    KNXT_PERSONAL_DATA = True


class RoadmapStep(BaseModel):
    class Status(models.TextChoices):
        TODO = "todo"
        IN_PROGRESS = "in_progress"
        DONE = "done"
        SKIPPED = "skipped"

    roadmap = models.ForeignKey(Roadmap, on_delete=models.CASCADE, related_name="steps")
    order = models.IntegerField()
    title = models.CharField(max_length=200)
    objective = models.TextField()
    est_hours = models.FloatField()
    week_start = models.IntegerField(default=1)
    week_end = models.IntegerField(default=1)
    subtopics = models.JSONField(default=list)
    milestone = models.TextField(blank=True)  # a checkpoint project or exercise
    resources = models.JSONField(default=list)  # catalog entries (id, title, url) chosen for this step
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.TODO)

    class Meta:
        ordering = ["order"]


class ResumeCheck(BaseModel):
    user = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="coach_resume_checks")
    resume_hash = models.CharField(max_length=16)
    target = models.CharField(max_length=200, blank=True)  # the goal or job it was checked against
    job_description = models.TextField(blank=True)
    score = models.FloatField()
    checks = models.JSONField(default=dict)  # deterministic: sections, length, keyword coverage, ATS risks
    sections = models.JSONField(default=list)
    suggestions = models.JSONField(default=list)  # before/after; flagged when they add unsupported claims
    previous_score = models.FloatField(null=True, blank=True)

    KNXT_PERSONAL_DATA = True


class ResumeDraft(BaseModel):
    user = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="coach_resume_drafts")
    kind = models.CharField(max_length=8)  # build | improve
    target_role = models.CharField(max_length=120, blank=True)
    markdown = models.TextField()
    unverified = models.JSONField(default=list)  # claims not found in the candidate's facts (replaced by placeholders)

    KNXT_PERSONAL_DATA = True


class InterviewSummary(BaseModel):
    user = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="coach_interview_summaries")
    session_id = models.CharField(max_length=64, unique=True)  # the service's interview_id
    conversation = models.ForeignKey(Conversation, null=True, blank=True, on_delete=models.SET_NULL)
    role = models.CharField(max_length=120)
    assessment_mode = models.CharField(max_length=16)
    overall = models.FloatField(null=True, blank=True)
    strengths = models.JSONField(default=list)
    improvements = models.JSONField(default=list)
    practice_topics = models.JSONField(default=list)

    KNXT_PERSONAL_DATA = True


class RoadmapTask(BaseModel):
    """One concrete piece of a stage, placed in a week: something to learn, practise, prove, ask for or drill."""

    class Kind(models.TextChoices):
        LEARN = "learn"
        PRACTICE = "practice"
        PROOF = "proof"  # an artifact that shows a skill (it moves readiness most)
        OUTREACH = "outreach"
        DRILL = "drill"

    class Status(models.TextChoices):
        TODO = "todo"
        DONE = "done"
        SKIPPED = "skipped"  # dropped by "make it lighter"
        BLOCKED = "blocked"  # waiting on someone (a crit, shadowing): a fallback micro-task stands in

    roadmap = models.ForeignKey(Roadmap, on_delete=models.CASCADE, related_name="tasks")
    step = models.ForeignKey(RoadmapStep, on_delete=models.CASCADE, related_name="tasks")
    order = models.IntegerField()
    week = models.IntegerField()
    title = models.CharField(max_length=200)
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.LEARN)
    minutes = models.IntegerField()
    skills = models.JSONField(default=list)
    leverage = models.CharField(max_length=6, default="medium")  # low | medium | high: how much it moves readiness
    needs_others = models.BooleanField(default=False)  # depends on someone else (blocked -> fallback micro-task)
    artifact = models.CharField(max_length=40, blank=True)  # an artifact template kind, for proof tasks
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.TODO)
    note = models.CharField(max_length=300, blank=True)  # why it moved or was dropped; the proof link when done
    replaces = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="fallbacks")

    class Meta:
        ordering = ["week", "order"]


class CalendarBlock(BaseModel):
    """A 45-60 minute focus session for one or more tasks, at a time that fits the candidate's week."""

    roadmap = models.ForeignKey(Roadmap, on_delete=models.CASCADE, related_name="blocks")
    week = models.IntegerField()
    starts_at = models.DateTimeField()  # UTC
    minutes = models.IntegerField()
    title = models.CharField(max_length=200)
    task_ids = models.JSONField(default=list)

    class Meta:
        ordering = ["starts_at"]


class CoachPreferences(BaseModel):
    """The intake answers, reused by every plan: weekly hours, target readiness and when the candidate studies."""

    user = models.OneToOneField(USER, on_delete=models.CASCADE, related_name="coach_preferences")
    hours_band = models.CharField(max_length=8, default="4-6")
    readiness = models.CharField(max_length=8, default="6m")
    days = models.JSONField(default=list)  # weekday numbers (0 = Monday); empty = chosen from the hours band
    time_of_day = models.CharField(max_length=10, default="evening")  # morning | lunch | evening
    timezone = models.CharField(max_length=60, default="Asia/Kolkata")

    KNXT_PERSONAL_DATA = True


class DrillSession(BaseModel):
    """A practice drill: a mock critique, stakeholder pushback or leadership interview, with feedback per answer."""

    user = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="coach_drills")
    kind = models.CharField(max_length=24)  # stakeholder_pushback | design_critique | leadership_interview | ...
    role = models.CharField(max_length=120)
    scenario = models.JSONField(default=dict)  # {setting, counterpart, goal}
    turns = models.JSONField(default=list)  # [{prompt, answer, feedback}]
    status = models.CharField(max_length=10, default="active")  # active | done
    overall = models.FloatField(null=True, blank=True)

    KNXT_PERSONAL_DATA = True
