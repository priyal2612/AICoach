"""Copies of the knxt.contracts DTOs the coach uses: ActorRef (knxt.contracts.actor) and Transcript
(knxt.contracts.voice)."""

from __future__ import annotations

from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ActorKind(StrEnum):
    USER = "user"
    GUEST = "guest"
    ANONYMOUS = "anonymous"
    SYSTEM = "system"
    SERVICE = "service"


class ActorRef(BaseModel):
    model_config = ConfigDict(frozen=True)

    kind: ActorKind
    id: UUID | None = None
    org_id: UUID | None = None
    masked: bool = False
    ip: str | None = None
    reason: str | None = None
    # the AI Interview service's tenant (the host platform) the user belongs to; None: this deployment's own users
    tenant_id: UUID | None = None

    # ---- constructors
    @classmethod
    def user(cls, user_id: UUID, *, org_id: UUID | None = None, ip: str | None = None,
             tenant_id: UUID | None = None) -> ActorRef:
        return cls(kind=ActorKind.USER, id=user_id, org_id=org_id, ip=ip, tenant_id=tenant_id)

    @classmethod
    def guest(cls, guest_id: UUID, *, ip: str | None = None) -> ActorRef:
        return cls(kind=ActorKind.GUEST, id=guest_id, masked=True, ip=ip)

    @classmethod
    def anonymous(cls, *, ip: str | None = None) -> ActorRef:
        return cls(kind=ActorKind.ANONYMOUS, masked=True, ip=ip)

    @classmethod
    def system(cls, reason: str, *, org_id: UUID | None = None) -> ActorRef:
        if not reason:
            raise ValueError("system actors must say why they act")
        return cls(kind=ActorKind.SYSTEM, org_id=org_id, reason=reason)

    @classmethod
    def service(cls, name: str, *, org_id: UUID | None = None) -> ActorRef:
        return cls(kind=ActorKind.SERVICE, org_id=org_id, reason=name)

    # ---- helpers
    def in_org(self, org_id: UUID | None) -> ActorRef:
        return self.model_copy(update={"org_id": org_id})

    @property
    def is_user(self) -> bool:
        return self.kind is ActorKind.USER

    @property
    def is_guest(self) -> bool:
        return self.kind is ActorKind.GUEST

    @property
    def is_system(self) -> bool:
        return self.kind in (ActorKind.SYSTEM, ActorKind.SERVICE)


class Contract(BaseModel):
    """Base for every DTO: immutable, no unknown fields."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class Transcript(Contract):
    """Speech-to-text output: the text (translated to English) and the detected language."""

    text: str
    language: str | None = None
