"""Restores. A restore is planned first (the preview), then executed with the plan's hash;
a destructive one also needs the typed confirmation phrase."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from backupvault.core.db import Base, new_id

RESTORE_STATUSES = ("planned", "queued", "running", "succeeded", "failed", "cancelled")


class RestoreJob(Base):
    __tablename__ = "restore_jobs"
    __noun__ = "Restore"
    __table_args__ = (
        CheckConstraint(
            "status IN ('planned', 'queued', 'running', 'succeeded', 'failed', 'cancelled')",
            name="ck_restore_jobs_status",
        ),
        Index("ix_restore_jobs_org_created", "org_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("backup_jobs.id", ondelete="CASCADE"), nullable=False
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("backup_runs.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="planned")
    target_server_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("servers.id", ondelete="CASCADE"), nullable=False
    )
    # What the person asked for: target (connection or directory), tables, paths, timestamp.
    request: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    plan: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    plan_hash: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    overwrite: Mapped[bool] = mapped_column(nullable=False, default=False)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)
    requested_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
