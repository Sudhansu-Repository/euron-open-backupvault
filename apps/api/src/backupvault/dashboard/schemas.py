from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from backupvault.core.schemas import ApiModel


class DayPoint(ApiModel):
    day: date
    succeeded: int
    failed: int


class Activity(ApiModel):
    kind: str
    at: datetime
    title: str
    status: str
    ref_id: uuid.UUID
    job_id: uuid.UUID | None = None


class ReadinessRow(ApiModel):
    job_id: uuid.UUID
    job_name: str
    kind: str
    score: int
    level: str
    headline: str


class NextRun(ApiModel):
    job_id: uuid.UUID
    job_name: str
    at: datetime


class LastSuccess(ApiModel):
    job_id: uuid.UUID
    job_name: str
    at: datetime


class OverviewOut(ApiModel):
    servers_total: int
    servers_online: int
    databases: int
    file_sources: int
    jobs: int
    jobs_enabled: int
    backups_succeeded_30d: int
    backups_failed_30d: int
    storage_bytes: int
    copies: int
    last_success: LastSuccess | None
    next_run: NextRun | None
    readiness_levels: dict[str, int]
    readiness_average: int | None
    readiness: list[ReadinessRow]
    series: list[DayPoint]
    activity: list[Activity]
    alerts: list[dict[str, Any]]
