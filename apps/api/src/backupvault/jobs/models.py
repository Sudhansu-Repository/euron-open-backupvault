"""Backup jobs: what to protect, where to put it, how often and how long to keep it."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from backupvault.core.db import Base, TimestampMixin, new_id

JOB_KINDS = ("database", "files")
SCHEDULE_KINDS = ("manual", "interval", "cron")


class BackupJob(TimestampMixin, Base):
    __tablename__ = "backup_jobs"
    __noun__ = "Backup job"
    __table_args__ = (
        UniqueConstraint("org_id", "name", name="uq_backup_jobs_org_name"),
        CheckConstraint("kind IN ('database', 'files')", name="ck_backup_jobs_kind"),
        CheckConstraint(
            "schedule_kind IN ('manual', 'interval', 'cron')", name="ck_backup_jobs_schedule"
        ),
        CheckConstraint("mode IN ('full', 'incremental')", name="ck_backup_jobs_mode"),
        CheckConstraint(
            "(kind = 'database' AND connection_id IS NOT NULL AND source_id IS NULL) OR "
            "(kind = 'files' AND source_id IS NOT NULL AND connection_id IS NULL)",
            name="ck_backup_jobs_resource",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    server_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("servers.id", ondelete="RESTRICT"), nullable=False
    )
    connection_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("db_connections.id", ondelete="RESTRICT")
    )
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("file_sources.id", ondelete="RESTRICT")
    )
    key_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("encryption_keys.id", ondelete="RESTRICT"), nullable=False
    )
    policy_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("retention_policies.id", ondelete="SET NULL")
    )
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    schedule_kind: Mapped[str] = mapped_column(String(16), nullable=False, default="manual")
    schedule_every_s: Mapped[int | None] = mapped_column(Integer)
    schedule_cron: Mapped[str | None] = mapped_column(String(100))
    window_start: Mapped[str | None] = mapped_column(String(5))  # "HH:MM", UTC
    window_end: Mapped[str | None] = mapped_column(String(5))
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # files only: incremental runs between full ones (0 means every run is full).
    mode: Mapped[str] = mapped_column(String(16), nullable=False, default="full")
    full_every: Mapped[int] = mapped_column(Integer, nullable=False, default=7)
    compression_level: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    bandwidth_kbps: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    retry_max: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    verify_after: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    recovery_test_every_days: Mapped[int | None] = mapped_column(Integer)
    recovery_checks: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class JobDestination(Base):
    __tablename__ = "job_destinations"

    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("backup_jobs.id", ondelete="CASCADE"), primary_key=True
    )
    destination_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("destinations.id", ondelete="RESTRICT"), primary_key=True
    )
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
