"""Where artifacts are stored: a local path, an S3-compatible bucket or an SFTP server.
Credentials are sealed; non-secret settings (bucket, endpoint, host, path) are readable."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from backupvault.core.db import Base, TimestampMixin, new_id

KINDS = ("local", "s3", "sftp")


class Destination(TimestampMixin, Base):
    __tablename__ = "destinations"
    __noun__ = "Destination"
    __table_args__ = (
        UniqueConstraint("org_id", "name", name="uq_destinations_org_name"),
        CheckConstraint("kind IN ('local', 's3', 'sftp')", name="ck_destinations_kind"),
        CheckConstraint("status IN ('unknown', 'ok', 'error')", name="ck_destinations_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    secrets_sealed: Mapped[bytes | None] = mapped_column(LargeBinary)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="unknown")
    status_detail: Mapped[str] = mapped_column(Text, nullable=False, default="")
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    free_bytes: Mapped[int | None] = mapped_column(BigInteger)
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
