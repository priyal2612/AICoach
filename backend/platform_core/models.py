"""Infrastructure tables shared by both apps. None of them holds business data of its own:

* GraphCheckpoint / GraphWrite - LangGraph checkpoints (where a graph run stopped), not business records.
* OutboxEvent - events written in the same transaction as the change they announce, delivered afterwards.
* IdempotencyRecord - the stored result of a mutation, replayed when the same Idempotency-Key comes again.
* AccessAudit - who opened sensitive material (recordings, proctoring flags, reports) and why.
"""

from __future__ import annotations

from typing import Any

from django.db import models

from platform_core.errors import BaseModel


class GraphCheckpoint(BaseModel):
    thread_id = models.CharField(max_length=120)
    namespace = models.CharField(max_length=200, blank=True)
    checkpoint_id = models.CharField(max_length=64)
    parent_id = models.CharField(max_length=64, blank=True)
    type = models.CharField(max_length=40)
    checkpoint = models.BinaryField()
    metadata_type = models.CharField(max_length=40)
    metadata = models.BinaryField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["thread_id", "namespace", "checkpoint_id"],
                                               name="graph_checkpoint_unique")]
        indexes = [models.Index(fields=["thread_id", "namespace", "-checkpoint_id"])]

    def configurable(self) -> dict[str, Any]:
        return {"thread_id": self.thread_id, "checkpoint_ns": self.namespace, "checkpoint_id": self.checkpoint_id}


class GraphWrite(BaseModel):
    thread_id = models.CharField(max_length=120)
    namespace = models.CharField(max_length=200, blank=True)
    checkpoint_id = models.CharField(max_length=64)
    task_id = models.CharField(max_length=64)
    task_path = models.CharField(max_length=200, blank=True)
    idx = models.IntegerField()
    channel = models.CharField(max_length=120)
    type = models.CharField(max_length=40)
    value = models.BinaryField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["thread_id", "namespace", "checkpoint_id", "task_id", "idx"],
                                               name="graph_write_unique")]


class OutboxEvent(BaseModel):
    class Status(models.TextChoices):
        PENDING = "pending"
        DELIVERED = "delivered"
        FAILED = "failed"

    name = models.CharField(max_length=80, db_index=True)  # "interview.completed"
    key = models.CharField(max_length=120, unique=True)  # dedupe: one event per fact ("interview.completed:<id>")
    payload = models.JSONField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    attempts = models.IntegerField(default=0)
    last_error = models.CharField(max_length=300, blank=True)


class IdempotencyRecord(BaseModel):
    user_id = models.UUIDField()
    scope = models.CharField(max_length=80)  # "ai_interview.create"
    key = models.CharField(max_length=120)
    request_hash = models.CharField(max_length=64)
    status_code = models.IntegerField(null=True, blank=True)  # null while the first request is still running
    response = models.JSONField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user_id", "scope", "key"], name="idempotency_unique")]


class AccessAudit(BaseModel):
    actor_id = models.UUIDField(null=True, blank=True)
    actor_kind = models.CharField(max_length=12)
    action = models.CharField(max_length=40)  # "view_recording", "review_flags", "download_report", "delete"
    resource = models.CharField(max_length=120)  # "ai_interview.recording:<id>"
    reason = models.CharField(max_length=200, blank=True)
