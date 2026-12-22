"""Retention policies: how many backups to keep. The evaluator (runs/retention.py) can never
delete a protected backup or the last verified one, whatever a policy says."""

from __future__ import annotations

import uuid

from sqlalchemy import CheckConstraint, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from backupvault.core.db import Base, TimestampMixin, new_id


class RetentionPolicy(TimestampMixin, Base):
    __tablename__ = "retention_policies"
    __noun__ = "Retention policy"
    __table_args__ = (
        UniqueConstraint("org_id", "name", name="uq_retention_policies_org_name"),
        CheckConstraint(
            "keep_last >= 0 AND keep_daily >= 0 AND keep_weekly >= 0 AND keep_monthly >= 0",
            name="ck_retention_policies_counts",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    keep_last: Mapped[int] = mapped_column(Integer, nullable=False, default=7)
    keep_daily: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    keep_weekly: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    keep_monthly: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_age_days: Mapped[int | None] = mapped_column(Integer)
