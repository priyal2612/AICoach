"""Base models (copy of knxt.core.models.BaseModel). Every model has a UUIDv7 primary key and UTC timestamps."""

from __future__ import annotations

from django.db import models

from standalone.core.fields import UUIDv7Field


class BaseModel(models.Model):
    id = UUIDv7Field(primary_key=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True
