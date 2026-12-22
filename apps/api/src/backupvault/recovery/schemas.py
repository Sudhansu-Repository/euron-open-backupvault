from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from backupvault.core.schemas import ApiModel


class RecoveryTestOut(ApiModel):
    id: uuid.UUID
    org_id: uuid.UUID
    job_id: uuid.UUID
    job_name: str
    run_id: uuid.UUID
    trigger: str
    status: Literal["queued", "running", "passed", "failed", "error"]
    strength: str
    checks: list[dict[str, Any]]
    error: str | None
    duration_ms: int | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
