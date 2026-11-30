"""AI Coach's own records. Interview data is not here: the Coach keeps only the ids of sessions it launched and the
limited summaries AI Interview authorises (InterviewSummary).

    Conversation / Message   the chat, with each reply's cards and trace
    InterviewLaunch          a proposed interview awaiting the candidate's confirmation, then the session it created
    Roadmap / RoadmapStep    learning roadmaps (links only from the verified CatalogResource list)
    ResumeCheck              a resume evaluation against goals or a job description
    ResumeDraft              a built or improved resume, with its truthfulness check
    InterviewSummary         the authorised summary of an interview the candidate completed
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
    config = models.JSONField()  # the proposed InterviewConfig
    credits = models.IntegerField(default=0)
    required_consents = models.JSONField(default=list)
    thread_id = models.CharField(max_length=120)  # the graph run waiting for the confirmation
    session_id = models.UUIDField(null=True, blank=True)  # the AI Interview session it created (an id only)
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
    session_id = models.UUIDField(unique=True)
    conversation = models.ForeignKey(Conversation, null=True, blank=True, on_delete=models.SET_NULL)
    role = models.CharField(max_length=120)
    assessment_mode = models.CharField(max_length=16)
    overall = models.FloatField(null=True, blank=True)
    strengths = models.JSONField(default=list)
    improvements = models.JSONField(default=list)
    practice_topics = models.JSONField(default=list)

    KNXT_PERSONAL_DATA = True
