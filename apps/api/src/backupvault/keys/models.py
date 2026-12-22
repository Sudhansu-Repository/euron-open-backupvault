"""Encryption keys.

A key row is a key-encryption key (the *recovery key*). Backups are encrypted with a fresh
data key per run, and that data key is stored wrapped by this key, inside the artifact and
in the run row. The key itself is kept sealed (KMS or the local master key) and is never
written beside the data. Rotation creates a successor; retired keys stay so older backups
can still be restored.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from backupvault.core.db import Base, TimestampMixin, new_id


class EncryptionKey(TimestampMixin, Base):
    __tablename__ = "encryption_keys"
    __noun__ = "Encryption key"
    __table_args__ = (
        UniqueConstraint("org_id", "name", "version", name="uq_encryption_keys_name_version"),
        CheckConstraint("status IN ('active', 'retired')", name="ck_encryption_keys_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    kek_sealed: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    # First 16 hex characters of SHA-256 of the key: lets a person match a written-down
    # recovery key to this row without the row ever holding the key.
    fingerprint: Mapped[str] = mapped_column(String(32), nullable=False)
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    recovery_exported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    recovery_exports: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    recovery_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
