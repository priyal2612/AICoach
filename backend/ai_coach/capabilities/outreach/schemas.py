"""Outreach and ask scripts: input and the model's messages."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Purpose = Literal["referral", "recommendation", "shadowing", "informational", "mentorship", "crit_request",
                  "negotiation"]
Channel = Literal["linkedin", "email", "whatsapp"]


class OutreachArgs(BaseModel):
    purpose: Purpose = "referral"
    company: str = Field(default="", max_length=120)
    role: str = Field(default="", max_length=120)
    recipient: str = Field(default="", max_length=120, description="who they are to the candidate: former manager, "
                                                                   "alum, peer, a lead at the company ...")
    channels: list[Channel] = Field(default=["linkedin", "email"], max_length=3)
    context: str = Field(default="", max_length=600, description="anything the candidate wants to mention")


class MessageOut(BaseModel):
    channel: Channel
    subject: str = Field(default="", max_length=120, description="email only")
    body: str = Field(max_length=1500)


class OutreachOut(BaseModel):
    messages: list[MessageOut] = Field(min_length=1, max_length=3)
    follow_up: str = Field(max_length=600, description="a short follow-up to send after 5-7 days of silence")
    tips: list[str] = Field(default=[], max_length=3)
