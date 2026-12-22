from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import Field, field_validator

from backupvault.core.schemas import ApiModel

ServerStatus = Literal["pending", "ready", "offline"]
LABEL = r"^[a-z0-9][a-z0-9._-]{0,31}$"


def clean_labels(v: list[str] | None) -> list[str] | None:
    if v is None:
        return None
    out = sorted({label.strip().lower() for label in v if label.strip()})
    for label in out:
        if not re.match(LABEL, label):
            raise ValueError(f"label {label!r}: lower case letters, digits, . _ -")
    return out


class ServerCreate(ApiModel):
    org_id: uuid.UUID
    name: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9 ._-]*$")
    labels: list[str] = Field(default_factory=list, max_length=20)

    _labels = field_validator("labels")(clean_labels)


class ServerUpdate(ApiModel):
    name: str | None = Field(
        None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9 ._-]*$"
    )
    labels: list[str] | None = Field(None, max_length=20)

    _labels = field_validator("labels")(clean_labels)


class ServerOut(ApiModel):
    id: uuid.UUID
    org_id: uuid.UUID
    name: str
    status: ServerStatus
    status_detail: str
    hostname: str | None
    os_name: str | None
    arch: str | None
    agent_version: str | None
    docker_version: str | None
    tools: dict[str, Any]
    scratch_free_bytes: int | None
    labels: list[str]
    last_seen_at: datetime | None
    enrolled: bool
    enrollment_pending: bool
    jobs: int
    created_at: datetime


class InstallCommand(ApiModel):
    command: str = Field(description="Run as root on the server. Valid once, for a short time")
    expires_at: datetime
    note: str
