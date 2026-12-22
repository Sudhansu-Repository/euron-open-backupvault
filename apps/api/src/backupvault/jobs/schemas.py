from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import Field, field_validator, model_validator

from backupvault.core.schemas import ApiModel
from backupvault.jobs.schedule import valid_cron, valid_hhmm
from backupvault.resources.schemas import NAME

JobKind = Literal["database", "files"]
ScheduleKind = Literal["manual", "interval", "cron"]
Level = Literal["unprotected", "at_risk", "unproven", "partial", "recoverable"]


class RecoveryCheck(ApiModel):
    name: str = Field(min_length=1, max_length=64)
    sql: str = Field(min_length=1, max_length=2000, description="One read-only statement")
    expect: str = Field(max_length=200, description="The first value it must return")

    @field_validator("sql")
    @classmethod
    def _read_only(cls, v: str) -> str:
        first = v.strip().split(None, 1)[0].lower() if v.strip() else ""
        if first not in {"select", "show", "pragma", "with"} or ";" in v.strip().rstrip(";"):
            raise ValueError("a recovery check is a single read-only SELECT")
        return v.strip().rstrip(";")


class Schedule(ApiModel):
    kind: ScheduleKind = "manual"
    every_s: int | None = Field(None, ge=300, le=366 * 86_400)
    cron: str | None = Field(None, max_length=100, description="Five fields, UTC")
    window_start: str | None = Field(None, description="HH:MM UTC")
    window_end: str | None = None

    @model_validator(mode="after")
    def _check(self) -> Schedule:
        if self.kind == "interval" and not self.every_s:
            raise ValueError("an interval schedule needs every_s (at least 300 seconds)")
        if self.kind == "cron" and not (self.cron and valid_cron(self.cron)):
            raise ValueError("enter a valid five-field cron expression, for example 0 2 * * *")
        for v in (self.window_start, self.window_end):
            if v and not valid_hhmm(v):
                raise ValueError("a backup window is HH:MM, UTC")
        if bool(self.window_start) != bool(self.window_end):
            raise ValueError("set both ends of the backup window or neither")
        return self


class JobCreate(ApiModel):
    org_id: uuid.UUID
    name: str = Field(min_length=1, max_length=64, pattern=NAME)
    connection_id: uuid.UUID | None = None
    source_id: uuid.UUID | None = None
    destination_ids: list[uuid.UUID] = Field(min_length=1, max_length=8)
    key_id: uuid.UUID
    policy_id: uuid.UUID | None = None
    schedule: Schedule = Field(default_factory=Schedule)
    enabled: bool = True
    mode: Literal["full", "incremental"] = "full"
    full_every: int = Field(7, ge=1, le=365)
    compression_level: int = Field(3, ge=1, le=19)
    bandwidth_kbps: int = Field(0, ge=0, le=10_000_000)
    priority: int = Field(5, ge=1, le=9)
    retry_max: int = Field(2, ge=0, le=10)
    verify_after: bool = True
    recovery_test_every_days: int | None = Field(None, ge=1, le=365)
    recovery_checks: list[RecoveryCheck] = Field(default_factory=list, max_length=10)

    @model_validator(mode="after")
    def _check(self) -> JobCreate:
        if bool(self.connection_id) == bool(self.source_id):
            raise ValueError("choose either a database connection or a file source")
        if self.mode == "incremental" and not self.source_id:
            raise ValueError("incremental backups apply to file sources")
        if len(set(self.destination_ids)) != len(self.destination_ids):
            raise ValueError("a destination can be listed once")
        return self


class JobUpdate(ApiModel):
    name: str | None = Field(None, min_length=1, max_length=64, pattern=NAME)
    destination_ids: list[uuid.UUID] | None = Field(None, min_length=1, max_length=8)
    key_id: uuid.UUID | None = None
    policy_id: uuid.UUID | None = None
    clear_policy: bool = False
    schedule: Schedule | None = None
    enabled: bool | None = None
    mode: Literal["full", "incremental"] | None = None
    full_every: int | None = Field(None, ge=1, le=365)
    compression_level: int | None = Field(None, ge=1, le=19)
    bandwidth_kbps: int | None = Field(None, ge=0, le=10_000_000)
    priority: int | None = Field(None, ge=1, le=9)
    retry_max: int | None = Field(None, ge=0, le=10)
    verify_after: bool | None = None
    recovery_test_every_days: int | None = Field(None, ge=1, le=365)
    clear_recovery_test: bool = False
    recovery_checks: list[RecoveryCheck] | None = Field(None, max_length=10)


class ComponentOut(ApiModel):
    key: str
    label: str
    points: int
    max_points: int
    ok: bool | None
    detail: str


class ReadinessOut(ApiModel):
    score: int
    level: Level
    headline: str
    never_tested: bool
    last_backup_at: datetime | None
    last_pass_at: datetime | None
    components: list[ComponentOut]


class DestinationRef(ApiModel):
    id: uuid.UUID
    name: str
    kind: str
    status: str


class JobOut(ApiModel):
    id: uuid.UUID
    org_id: uuid.UUID
    name: str
    kind: JobKind
    server_id: uuid.UUID
    server_name: str
    server_status: str
    resource_id: uuid.UUID
    resource_name: str
    resource_engine: str | None
    destinations: list[DestinationRef]
    key_id: uuid.UUID
    key_name: str
    key_version: int
    policy_id: uuid.UUID | None
    policy_name: str | None
    enabled: bool
    schedule: Schedule
    next_run_at: datetime | None
    last_run_at: datetime | None
    mode: str
    full_every: int
    compression_level: int
    bandwidth_kbps: int
    priority: int
    retry_max: int
    verify_after: bool
    recovery_test_every_days: int | None
    recovery_checks: list[dict[str, Any]]
    last_status: str | None
    active_run_id: uuid.UUID | None
    readiness: ReadinessOut
    created_at: datetime
