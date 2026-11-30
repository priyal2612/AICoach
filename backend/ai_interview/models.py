"""AI Interview's own records. Nothing outside this app reads these tables: other modules call ai_interview.public.

    InterviewSession    one interview: its configuration, lifecycle state, version, credit hold and timers
    Turn                one question and its answer (conversational or MCQ), with its quick evaluation
    SessionEvent        every lifecycle transition (the session's audit trail)
    Report              the final evaluation, generated in the background
    Consent             what the candidate agreed to (recording, proctoring), with the wording's version
    Recording           the candidate's audio/video recording, uploaded by the browser (recording consent only)
    ProctoringEvent     a raw browser/media signal (tab hidden, camera off ...), only when proctoring is enabled
    ReviewFlag          a rule's flag for human review - never a verdict
    QuestionBankItem    MCQ questions, reviewed or model-generated

Rows holding personal data set KNXT_PERSONAL_DATA (erased and exported by erasers.py / exporters.py). Business
records are the source of truth; LangGraph checkpoints (platform_core) only remember where a graph run stopped.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models

from platform_core.errors import BaseModel

USER = settings.AUTH_USER_MODEL


class InterviewSession(BaseModel):
    class Status(models.TextChoices):
        CONFIGURED = "configured"  # created; consents or confirmation still missing
        READY = "ready"  # everything agreed; not started
        ACTIVE = "active"  # started; the interviewer is preparing the next question
        AWAITING_ANSWER = "awaiting_answer"
        EVALUATING = "evaluating"  # an answer is being evaluated
        PAUSED = "paused"
        COMPLETING = "completing"  # no more questions
        REPORT_GENERATING = "report_generating"
        COMPLETED = "completed"
        CANCELLED = "cancelled"
        EXPIRED = "expired"
        FAILED = "failed"

    class Mode(models.TextChoices):
        CONVERSATIONAL = "conversational"
        MCQ = "mcq"
        CODING = "coding"

    class Channel(models.TextChoices):
        TEXT = "text"
        VOICE = "voice"
        VIDEO = "video"

    class Purpose(models.TextChoices):
        PRACTICE = "practice"
        ASSESSMENT = "assessment"

    class Visual(models.TextChoices):
        NONE = "none"  # the interviewer is voice-only; avatar values are added when that feature is built

    class Source(models.TextChoices):
        DIRECT = "direct"
        COACH = "coach"

    user = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="interview_sessions")
    version = models.IntegerField(default=0)  # optimistic lock: every state change increments it
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.CONFIGURED, db_index=True)
    status_before_pause = models.CharField(max_length=20, blank=True)
    # configuration (validated against domain/policies.py VALID_COMBINATIONS)
    assessment_mode = models.CharField(max_length=16, choices=Mode.choices)
    interaction_channel = models.CharField(max_length=8, choices=Channel.choices, default=Channel.TEXT)
    purpose = models.CharField(max_length=12, choices=Purpose.choices, default=Purpose.PRACTICE)
    proctoring_enabled = models.BooleanField(default=False)
    recording_enabled = models.BooleanField(default=False)
    interviewer_visual = models.CharField(max_length=16, choices=Visual.choices, default=Visual.NONE)
    language = models.CharField(max_length=8, default="en-IN")
    role = models.CharField(max_length=120)
    seniority = models.CharField(max_length=12, default="mid")
    focus = models.CharField(max_length=20, default="mixed")  # technical | behavioral | mixed | topic list (MCQ)
    topics = models.JSONField(default=list)  # MCQ topics / interview focus areas
    jd_text = models.TextField(blank=True)
    resume_text = models.TextField(blank=True)  # the resume the candidate uploaded for this interview
    custom_questions = models.JSONField(default=list)  # asked word for word, after the planned questions
    open_ended = models.BooleanField(default=False)  # no question count: it runs until the candidate ends it
    question_limit = models.IntegerField(default=5)
    plan = models.JSONField(default=list)  # the planned topics (conversational); kept here so a run can be rebuilt
    time_limit_s = models.IntegerField(null=True, blank=True)  # whole session (MCQ); per question in Turn
    # where it came from
    source = models.CharField(max_length=8, choices=Source.choices, default=Source.DIRECT)
    source_ref = models.CharField(max_length=80, blank=True)  # e.g. "coach_conversation:<id>" - an id, never content
    idempotency_key = models.CharField(max_length=120, blank=True)
    # credits
    credits = models.IntegerField(default=1)
    credit_hold_id = models.CharField(max_length=64, blank=True)
    credit_settled = models.CharField(max_length=10, blank=True)  # "" | committed | released
    # timing
    started_at = models.DateTimeField(null=True, blank=True)
    deadline_at = models.DateTimeField(null=True, blank=True)
    last_activity_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    end_reason = models.CharField(max_length=40, blank=True)

    KNXT_PERSONAL_DATA = True

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "idempotency_key"],
                                               condition=~models.Q(idempotency_key=""),
                                               name="interview_session_idempotency")]


class Turn(BaseModel):
    class Kind(models.TextChoices):
        QUESTION = "question"
        FOLLOW_UP = "follow_up"
        MCQ = "mcq"

    class Status(models.TextChoices):
        ASKED = "asked"
        ANSWERED = "answered"
        EVALUATED = "evaluated"
        TIMED_OUT = "timed_out"
        SKIPPED = "skipped"
        CANCELLED = "cancelled"  # generated, then withdrawn (the candidate interrupted: cancel_turn)

    session = models.ForeignKey(InterviewSession, on_delete=models.CASCADE, related_name="turns")
    n = models.IntegerField()  # order within the session (cancelled turns keep their number; it is never reused)
    kind = models.CharField(max_length=10, choices=Kind.choices)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ASKED)
    topic = models.CharField(max_length=120, blank=True)
    question = models.TextField()
    spoken_text = models.TextField(blank=True)  # what a voice/video interviewer says (reaction + question)
    notice = models.CharField(max_length=300, blank=True)  # a warning given before this question (off-topic)
    timings = models.JSONField(default=dict, blank=True)  # where the time of this answer went (ai_interview/timing.py)
    question_ref = models.ForeignKey("QuestionBankItem", null=True, blank=True, on_delete=models.SET_NULL)
    options = models.JSONField(default=list)  # MCQ choices (never the answer key)
    difficulty = models.CharField(max_length=8, blank=True)
    asked_at = models.DateTimeField(auto_now_add=True)
    deadline_at = models.DateTimeField(null=True, blank=True)
    answer = models.TextField(blank=True)
    answer_option = models.IntegerField(null=True, blank=True)
    answered_at = models.DateTimeField(null=True, blank=True)
    answer_key = models.CharField(max_length=120, blank=True)  # the submission's idempotency key
    resume_checkpoint_id = models.CharField(max_length=64, blank=True)  # where the graph waited for this answer
    score = models.FloatField(null=True, blank=True)
    evaluation = models.JSONField(null=True, blank=True)  # quick evaluation; shown per the purpose's policy

    class Meta:
        ordering = ["n"]
        constraints = [models.UniqueConstraint(fields=["session", "n"], name="turn_number_unique")]


class SessionEvent(BaseModel):
    session = models.ForeignKey(InterviewSession, on_delete=models.CASCADE, related_name="events")
    from_status = models.CharField(max_length=20)
    to_status = models.CharField(max_length=20)
    reason = models.CharField(max_length=120, blank=True)
    actor_kind = models.CharField(max_length=12)


class Report(BaseModel):
    class Status(models.TextChoices):
        PENDING = "pending"
        READY = "ready"
        FAILED = "failed"

    session = models.OneToOneField(InterviewSession, on_delete=models.CASCADE, related_name="report")
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDING)
    rubric_version = models.CharField(max_length=20, blank=True)
    overall = models.FloatField(null=True, blank=True)
    dimensions = models.JSONField(default=dict)
    strengths = models.JSONField(default=list)
    improvements = models.JSONField(default=list)
    practice_topics = models.JSONField(default=list)
    summary = models.TextField(blank=True)
    per_question = models.JSONField(default=list)
    readiness = models.CharField(max_length=24, blank=True)  # Strong | Ready with polish | Getting there | ...
    confidence = models.CharField(max_length=8, blank=True)  # normal | low (few answers, missing reviews)
    recommendation = models.TextField(blank=True)
    jd_coverage = models.JSONField(default=list)  # [{requirement, status, evidence}]
    checks = models.JSONField(default=dict)  # the fixed checks (evaluation/signals.py) and score notes
    error = models.CharField(max_length=200, blank=True)

    KNXT_PERSONAL_DATA = True


class Consent(BaseModel):
    class Kind(models.TextChoices):
        RECORDING = "recording"
        PROCTORING = "proctoring"
        AI_PROCESSING = "ai_processing"  # the answers are evaluated by AI

    session = models.ForeignKey(InterviewSession, on_delete=models.CASCADE, related_name="consents")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    granted = models.BooleanField()
    text_version = models.CharField(max_length=20)  # which wording the candidate saw
    withdrawn_at = models.DateTimeField(null=True, blank=True)

    KNXT_PERSONAL_DATA = True

    class Meta:
        constraints = [models.UniqueConstraint(fields=["session", "kind"], name="consent_unique")]


class Recording(BaseModel):
    class Status(models.TextChoices):
        RECORDING = "recording"
        READY = "ready"
        FAILED = "failed"
        DELETED = "deleted"

    session = models.ForeignKey(InterviewSession, on_delete=models.CASCADE, related_name="recordings")
    kind = models.CharField(max_length=10, default="video")  # video (camera + microphone) | audio
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.RECORDING)
    storage_key = models.CharField(max_length=200, blank=True)
    chunks = models.IntegerField(default=0)  # pieces uploaded so far, in order
    size_bytes = models.BigIntegerField(default=0)
    expires_at = models.DateTimeField()

    KNXT_PERSONAL_DATA = True


class ProctoringEvent(BaseModel):
    session = models.ForeignKey(InterviewSession, on_delete=models.CASCADE, related_name="proctoring_events")
    kind = models.CharField(max_length=24)
    at = models.DateTimeField()
    duration_ms = models.IntegerField(default=0)
    detail = models.JSONField(default=dict)

    KNXT_PERSONAL_DATA = True


class ReviewFlag(BaseModel):
    class Status(models.TextChoices):
        OPEN = "open"
        DISMISSED = "dismissed"  # reviewed: nothing to act on
        UPHELD = "upheld"  # reviewed: a human found it worth following up

    session = models.ForeignKey(InterviewSession, on_delete=models.CASCADE, related_name="review_flags")
    rule = models.CharField(max_length=40)
    severity = models.CharField(max_length=8)  # info | review
    summary = models.CharField(max_length=300)
    evidence = models.JSONField(default=list)  # ProctoringEvent ids
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)
    reviewer_id = models.UUIDField(null=True, blank=True)
    review_note = models.TextField(blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    KNXT_PERSONAL_DATA = True

    class Meta:
        constraints = [models.UniqueConstraint(fields=["session", "rule"], name="review_flag_rule_unique")]


class QuestionBankItem(BaseModel):
    topic = models.CharField(max_length=80, db_index=True)
    difficulty = models.CharField(max_length=8)  # easy | medium | hard
    question = models.TextField()
    options = models.JSONField()  # 4 choices
    correct_index = models.IntegerField()
    explanation = models.TextField()
    reviewed = models.BooleanField(default=False)  # model-generated items are unreviewed until a person checks them
    source = models.CharField(max_length=12, default="seed")  # seed | generated
