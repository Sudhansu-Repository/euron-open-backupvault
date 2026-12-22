from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from backupvault.core.schemas import ApiModel

RunStatus = Literal["queued", "running", "succeeded", "partial", "failed", "cancelled"]


class ArtifactOut(ApiModel):
    id: uuid.UUID
    destination_id: uuid.UUID
    destination_name: str
    destination_kind: str
    status: str
    size_bytes: int | None
    sha256: str | None
    object_key: str
    verified_at: datetime | None
    verify_error: str | None
    error: str | None


class RunOut(ApiModel):
    id: uuid.UUID
    org_id: uuid.UUID
    job_id: uuid.UUID
    job_name: str
    job_kind: str
    trigger: str
    status: RunStatus
    attempt: int
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    duration_ms: int | None
    error: str | None
    source_bytes: int | None
    stored_bytes: int | None
    stats: dict[str, Any]
    base_run_id: uuid.UUID | None
    protected: bool
    artifacts: list[ArtifactOut]
    restorable: bool


class RunDetail(RunOut):
    log: str
    fingerprint: dict[str, Any] | None


class ProtectIn(ApiModel):
    protected: bool


class EntryOut(ApiModel):
    path: str
    type: str
    size: int
    mode: int
    mtime: int
    in_archive: bool


class EntriesOut(ApiModel):
    total: int
    entries: list[EntryOut]
    truncated: bool = Field(False, description="More matches than the limit")
