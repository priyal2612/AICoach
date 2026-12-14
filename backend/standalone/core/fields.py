"""Model fields shared by every app."""

from __future__ import annotations

import uuid
from typing import Any

from django.db import models

from standalone.core.ids import uuid7


class UUIDv7Field(models.UUIDField):
    """UUID stored as BINARY(16) on MySQL (BYTEA on PostgreSQL, BLOB on SQLite) - half the index size of CHAR(32).

    Primary keys default to a fresh UUIDv7. Foreign keys to these columns get the same column type.
    """

    description = "UUIDv7 stored as 16 raw bytes"

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        if kwargs.get("primary_key"):
            kwargs.setdefault("default", uuid7)
            kwargs.setdefault("editable", False)
        super().__init__(*args, **kwargs)

    def get_internal_type(self) -> str:
        # Not "UUIDField": the backends' UUID converters expect hex strings, we store bytes.
        return "BinaryField"

    def db_type(self, connection: Any) -> str:
        return {"mysql": "binary(16)", "postgresql": "bytea"}.get(connection.vendor, "blob")

    def rel_db_type(self, connection: Any) -> str:
        return self.db_type(connection)

    def get_db_prep_value(self, value: Any, connection: Any, prepared: bool = False) -> bytes | None:
        if value is None:
            return None
        if not isinstance(value, uuid.UUID):
            value = self.to_python(value)
        return value.bytes

    def from_db_value(self, value: Any, expression: Any, connection: Any) -> uuid.UUID | None:
        if value is None:
            return None
        if isinstance(value, uuid.UUID):
            return value
        if isinstance(value, (bytes, bytearray, memoryview)):
            return uuid.UUID(bytes=bytes(value))
        return uuid.UUID(str(value))

    def to_python(self, value: Any) -> uuid.UUID | None:
        if isinstance(value, (bytes, bytearray, memoryview)) and len(value) == 16:
            return uuid.UUID(bytes=bytes(value))
        return super().to_python(value)
