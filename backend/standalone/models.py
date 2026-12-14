"""Stand-ins for KonnectNXT tables the coach reads through shared.platform (never directly):

* User - knxt.accounts.User: a UUIDv7 primary key, so coach rows key users exactly as they will in KonnectNXT.
* Profile - the candidate's profile (knxt.profiles): what profiles.get_snapshot() / get_resume_text() return.
* Job - open jobs (knxt.jobs): what jobs.search() / get() / recent() return.
* QuotaLedger - plan allowances (knxt.billing reserve / commit / release).
* UsageRecord - one row per AI provider call (knxt.ai.models.UsageRecord), written by standalone.ai.gateway.
"""

from __future__ import annotations

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models

from standalone.core.fields import UUIDv7Field
from standalone.core.models import BaseModel


class User(AbstractUser):
    id = UUIDv7Field(primary_key=True)


class Profile(BaseModel):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    headline = models.CharField(max_length=200, blank=True)
    current_role = models.CharField(max_length=120, blank=True)
    target_role = models.CharField(max_length=120, blank=True)
    years_experience = models.FloatField(default=0)
    education = models.CharField(max_length=200, blank=True)
    location = models.CharField(max_length=120, blank=True)
    skills = models.JSONField(default=list)  # [{"name", "level", "evidence"}]
    resume_text = models.TextField(blank=True)
    resume_name = models.CharField(max_length=200, blank=True)  # the uploaded file's name
    plan = models.CharField(max_length=20, default="free")
    # where they are: "fresher" (student or graduate, no full-time job yet) | "experienced" | "" (not said)
    career_stage = models.CharField(max_length=12, blank=True)
    current_company = models.CharField(max_length=120, blank=True)
    graduation_year = models.PositiveSmallIntegerField(null=True, blank=True)
    # what they have done, as they entered it (or as read from the resume, then checked by them):
    # [{"title", "org", "start", "end", "current", "summary"}] - internships count as experience
    experience = models.JSONField(default=list, blank=True)
    projects = models.JSONField(default=list, blank=True)

    KNXT_PERSONAL_DATA = True


class Job(BaseModel):
    title = models.CharField(max_length=200)
    company = models.CharField(max_length=200)
    location = models.CharField(max_length=120, blank=True)
    description = models.TextField()


class QuotaLedger(BaseModel):
    class Status(models.TextChoices):
        RESERVED = "reserved"
        COMMITTED = "committed"
        RELEASED = "released"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    feature = models.CharField(max_length=20)
    quantity = models.IntegerField(default=1)  # credits held (an interview's cost depends on its channel)
    idempotency_key = models.CharField(max_length=120, null=True, blank=True, unique=True)  # a retry finds its hold
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.RESERVED)


class UsageRecord(BaseModel):
    user_id = models.UUIDField(null=True, blank=True, db_index=True)
    actor_kind = models.CharField(max_length=12)
    kind = models.CharField(max_length=12)  # generate | stream | speech
    task = models.CharField(max_length=80)
    prompt_version = models.CharField(max_length=16, blank=True)
    model = models.CharField(max_length=120)
    provider = models.CharField(max_length=20)
    input_tokens = models.IntegerField(default=0)
    output_tokens = models.IntegerField(default=0)
    cost_usd = models.DecimalField(max_digits=12, decimal_places=6, default=0)
    cost_inr = models.DecimalField(max_digits=12, decimal_places=4, default=0)  # Sarvam bills in rupees
    characters = models.IntegerField(default=0)  # text to speech, translation
    audio_ms = models.IntegerField(default=0)  # speech to text (billed per started second)
    ref = models.CharField(max_length=80, blank=True, db_index=True)  # what the call was for: "interview:<id>"
    module = models.CharField(max_length=40, blank=True, db_index=True)  # the AI career tool: "resume_score"
    tool_run = models.CharField(max_length=40, blank=True, db_index=True)  # the ToolRun the call belongs to
    latency_ms = models.IntegerField(default=0)
    attempts = models.IntegerField(default=0)
    outcome = models.CharField(max_length=12)  # ok | refused | invalid | unavailable
    error_code = models.CharField(max_length=40, blank=True)


class ToolRun(BaseModel):
    """One use of an AI career tool (coach/modules): who, which tool and action, how it ended and how long it took.
    Its AI calls are the UsageRecords with tool_run = this id (model, tokens, cost), added up when read."""

    user_id = models.UUIDField(null=True, blank=True, db_index=True)
    module = models.CharField(max_length=40, db_index=True)
    action = models.CharField(max_length=40)
    status = models.CharField(max_length=10)  # ok | error
    http_status = models.IntegerField(default=200)
    error_code = models.CharField(max_length=40, blank=True)
    latency_ms = models.IntegerField(default=0)
    streamed = models.BooleanField(default=False)
