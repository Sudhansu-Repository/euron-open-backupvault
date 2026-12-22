"""Runs and the artifacts they produce.

A run is one attempt at protecting one resource; its artifacts are the encrypted copies, one
per destination. Retries reuse the run row and the same object keys, so a retried run
overwrites its own objects atomically and never leaves a duplicate or a partial artifact.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from backupvault.core.db import Base, new_id

RUN_STATUSES = ("queued", "running", "succeeded", "partial", "failed", "cancelled")
ARTIFACT_STATUSES = (
    "available",
    "verified",
    "corrupt",
    "missing",
    "failed",
    "deleting",
    "deleted",
)
FINISHED_RUN_STATUSES = ("succeeded", "partial", "failed", "cancelled")
# Artifacts whose bytes exist at a destination and can be restored from.
LIVE_ARTIFACT_STATUSES = ("available", "verified")


class BackupRun(Base):
    __tablename__ = "backup_runs"
    __noun__ = "Backup run"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'partial', 'failed', 'cancelled')",
            name="ck_backup_runs_status",
        ),
        UniqueConstraint("job_id", "idempotency_key", name="uq_backup_runs_job_idempotency"),
        Index("ix_backup_runs_job_created", "job_id", "created_at"),
        Index("ix_backup_runs_org_created", "org_id", "created_at"),
        Index(
            "ix_backup_runs_claim",
            "priority",
            "not_before",
            postgresql_where="status = 'queued'",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("backup_jobs.id", ondelete="CASCADE"), nullable=False
    )
    trigger: Mapped[str] = mapped_column(String(16), nullable=False, default="manual")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued")
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    not_before: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    idempotency_key: Mapped[str | None] = mapped_column(String(100))
    claimed_by: Mapped[str | None] = mapped_column(String(200))
    key_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("encryption_keys.id", ondelete="RESTRICT")
    )
    # The data key of this run, wrapped by the recovery key. Not secret on its own.
    wrapped_dek: Mapped[bytes | None] = mapped_column(LargeBinary)
    # files: the run whose index this incremental builds on (null for a full backup).
    base_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("backup_runs.id", ondelete="SET NULL")
    )
    error: Mapped[str | None] = mapped_column(Text)
    log_excerpt: Mapped[str] = mapped_column(Text, nullable=False, default="")
    log_key: Mapped[str | None] = mapped_column(String(255))
    source_bytes: Mapped[int | None] = mapped_column(BigInteger)
    stored_bytes: Mapped[int | None] = mapped_column(BigInteger)
    stats: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    fingerprint: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    requested_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Retention protection: a protected run is never deleted by a policy.
    protected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class BackupArtifact(Base):
    __tablename__ = "backup_artifacts"
    __noun__ = "Backup artifact"
    __table_args__ = (
        CheckConstraint(
            "status IN ('available', 'verified', 'corrupt', 'missing', 'failed', "
            "'deleting', 'deleted')",
            name="ck_backup_artifacts_status",
        ),
        UniqueConstraint("run_id", "destination_id", name="uq_backup_artifacts_run_destination"),
        Index("ix_backup_artifacts_job_status", "job_id", "status"),
        Index("ix_backup_artifacts_destination", "destination_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("backup_runs.id", ondelete="CASCADE"), nullable=False
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("backup_jobs.id", ondelete="CASCADE"), nullable=False
    )
    destination_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("destinations.id", ondelete="RESTRICT"), nullable=False
    )
    object_key: Mapped[str] = mapped_column(String(512), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    sha256: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="available")
    error: Mapped[str | None] = mapped_column(Text)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verify_error: Mapped[str | None] = mapped_column(Text)
    repair_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_repair_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delete_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verify_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verifying_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class RunManifest(Base):
    """The index of a files run (every path with its size, mode, mtime and hash) or the
    fingerprint of a database run. Kept apart from ``backup_runs`` so listing runs never
    reads a large JSON document."""

    __tablename__ = "run_manifests"

    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("backup_runs.id", ondelete="CASCADE"), primary_key=True
    )
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    entries: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    deleted: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    entry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
