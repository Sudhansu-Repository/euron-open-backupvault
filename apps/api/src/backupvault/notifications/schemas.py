from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field, model_validator

from backupvault.core.schemas import ApiModel
from backupvault.notifications.models import EVENTS
from backupvault.resources.schemas import NAME

Kind = Literal["webhook", "slack", "discord", "email"]


class ChannelCreate(ApiModel):
    org_id: uuid.UUID
    name: str = Field(min_length=1, max_length=64, pattern=NAME)
    kind: Kind
    target: str = Field(
        min_length=3, max_length=2000, description="A URL, or comma separated email addresses"
    )
    events: list[str] = Field(default_factory=lambda: list(EVENTS), min_length=1)
    enabled: bool = True

    @model_validator(mode="after")
    def _check(self) -> ChannelCreate:
        bad = [e for e in self.events if e not in EVENTS]
        if bad:
            raise ValueError(f"unknown events: {', '.join(bad)}")
        t = self.target.strip()
        if self.kind == "email":
            addrs = [a.strip() for a in t.split(",") if a.strip()]
            if not addrs or any("@" not in a or " " in a for a in addrs) or len(addrs) > 20:
                raise ValueError("enter one to twenty email addresses separated by commas")
            self.target = ",".join(addrs)
        elif not t.startswith(("http://", "https://")):
            raise ValueError("the URL must start with https:// (or http:// for a local receiver)")
        return self


class ChannelUpdate(ApiModel):
    name: str | None = Field(None, min_length=1, max_length=64, pattern=NAME)
    events: list[str] | None = Field(None, min_length=1)
    enabled: bool | None = None


class ChannelOut(ApiModel):
    id: uuid.UUID
    org_id: uuid.UUID
    name: str
    kind: Kind
    summary: str
    events: list[str]
    enabled: bool
    last_status: str | None
    last_detail: str | None
    last_sent_at: datetime | None
    created_at: datetime


class EventOut(ApiModel):
    id: int
    channel_id: uuid.UUID | None
    channel_name: str | None
    event: str
    subject: str
    status: str
    detail: str | None
    created_at: datetime
