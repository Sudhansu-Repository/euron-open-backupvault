from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import Field

from backupvault.core.schemas import ApiModel
from backupvault.resources.schemas import NAME


class PolicyIn(ApiModel):
    name: str = Field(min_length=1, max_length=64, pattern=NAME)
    keep_last: int = Field(7, ge=0, le=10_000)
    keep_daily: int = Field(0, ge=0, le=3_650)
    keep_weekly: int = Field(0, ge=0, le=520)
    keep_monthly: int = Field(0, ge=0, le=240)
    max_age_days: int | None = Field(None, ge=1, le=36_500)


class PolicyCreate(PolicyIn):
    org_id: uuid.UUID


class PolicyUpdate(ApiModel):
    name: str | None = Field(None, min_length=1, max_length=64, pattern=NAME)
    keep_last: int | None = Field(None, ge=0, le=10_000)
    keep_daily: int | None = Field(None, ge=0, le=3_650)
    keep_weekly: int | None = Field(None, ge=0, le=520)
    keep_monthly: int | None = Field(None, ge=0, le=240)
    max_age_days: int | None = Field(None, ge=1, le=36_500)


class PolicyOut(PolicyIn):
    id: uuid.UUID
    org_id: uuid.UUID
    jobs: int
    created_at: datetime
