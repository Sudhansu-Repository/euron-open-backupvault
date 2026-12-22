from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field

from backupvault.core.schemas import ApiModel


class KeyCreate(ApiModel):
    org_id: uuid.UUID
    name: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9 ._-]*$")


class KeyOut(ApiModel):
    id: uuid.UUID
    org_id: uuid.UUID
    name: str
    version: int
    status: Literal["active", "retired"]
    fingerprint: str
    created_at: datetime
    retired_at: datetime | None
    recovery_exported_at: datetime | None
    recovery_exports: int
    recovery_verified_at: datetime | None
    jobs: int
    runs: int


class RecoveryKeyOut(ApiModel):
    recovery_key: str = Field(
        description=(
            "Shown now and never stored in readable form. "
            "Write it down or put it in a password manager"
        )
    )
    key_id: uuid.UUID
    fingerprint: str
    instructions: str


class CustodyCheck(ApiModel):
    recovery_key: str = Field(min_length=20, max_length=400)


class CustodyResult(ApiModel):
    ok: bool
    proven_on_run_id: uuid.UUID | None
    detail: str
