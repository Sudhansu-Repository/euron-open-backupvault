from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import Field, StringConstraints, model_validator

from backupvault.core.schemas import ApiModel
from backupvault.resources.schemas import clean_path

# schema.table with plain identifiers, the form pg_restore list files need.
TABLE_NAME = r"^[A-Za-z_][A-Za-z0-9_$]*\.[A-Za-z_][A-Za-z0-9_$]*$"


class RestoreTarget(ApiModel):
    server_id: uuid.UUID | None = Field(
        None, description="Files: the server to restore onto. Databases: taken from the connection"
    )
    connection_id: uuid.UUID | None = Field(None, description="Databases: where to restore")
    path: str | None = Field(None, description="Files: an absolute directory on the server")

    @model_validator(mode="after")
    def _path(self) -> RestoreTarget:
        if self.path:
            self.path = clean_path(self.path)
        return self


class RestorePlanIn(ApiModel):
    org_id: uuid.UUID
    run_id: uuid.UUID | None = Field(None, description="A specific backup")
    job_id: uuid.UUID | None = Field(
        None, description="With 'at': the newest backup at or before that time"
    )
    at: datetime | None = Field(
        None,
        description=(
            "With job_id: restore the newest backup of the job that finished at or before this "
            "time. Nothing is replayed on top of it (no point in time recovery), so changes "
            "made after that backup are not included."
        ),
    )
    target: RestoreTarget
    tables: list[Annotated[str, StringConstraints(pattern=TABLE_NAME)]] = Field(
        default_factory=list,
        max_length=100,
        description=(
            "PostgreSQL only: restore just these tables, each written schema.table "
            "(for example public.customers). Each comes back with its rows, defaults, "
            "sequences, primary key, unique and check constraints and indexes; foreign keys "
            "are not restored."
        ),
    )
    paths: list[str] = Field(
        default_factory=list,
        max_length=200,
        description=(
            "Files: restore only these paths or directories, written as they appear in the "
            "backup's file list without a leading slash (for example srv/app/uploads). They keep "
            "their full source path under the target directory."
        ),
    )

    @model_validator(mode="after")
    def _source(self) -> RestorePlanIn:
        if not self.run_id and not (self.job_id and self.at):
            raise ValueError(
                "choose a backup (run_id) or a job and a point in time (job_id and at)"
            )
        return self


class RestoreExecuteIn(ApiModel):
    plan_hash: str = Field(min_length=64, max_length=64)
    overwrite: bool = False
    confirm_text: str = Field(
        "", max_length=300, description="The phrase from the plan, typed, for an overwrite"
    )


class RestoreOut(ApiModel):
    id: uuid.UUID
    org_id: uuid.UUID
    job_id: uuid.UUID
    job_name: str
    run_id: uuid.UUID
    status: Literal["planned", "queued", "running", "succeeded", "failed", "cancelled"]
    request: dict[str, Any]
    plan: dict[str, Any]
    plan_hash: str
    overwrite: bool
    result: dict[str, Any] | None
    error: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
