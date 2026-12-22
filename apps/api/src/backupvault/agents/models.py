"""Operations queued for a server agent.

The agent never accepts a connection: it long-polls the gateway for the next operation
queued for its own server. Every operation is one of the fixed kinds in ``OPS``, its
parameters are validated by the control plane before it is queued and by the agent before
it runs, and the envelope the agent receives is signed with the installation's Ed25519
key, which the agent pinned when it enrolled.

Rows never hold a plaintext secret: ``params`` is what the audit trail and the API may
show; database passwords, destination credentials and data keys travel sealed in
``sealed_secrets`` and are opened only at delivery, inside the signed envelope.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, LargeBinary, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from backupvault.core.db import Base, new_id

# The complete list of operations an agent will run. apps/agent/internal/ops has the same
# list; tests/unit/agents/test_ops.py keeps them in sync.
OPS = (
    "agent.info",
    "dest.check",
    "db.check",
    "backup.database",
    "backup.files",
    "restore.database",
    "restore.files",
    "recovery.test",
    "artifact.verify",
    "artifact.copy",
    "artifact.delete",
)
JOB_STATUSES = ("queued", "delivered", "succeeded", "failed", "expired")


class AgentJob(Base):
    __tablename__ = "agent_jobs"
    __noun__ = "Agent operation"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'delivered', 'succeeded', 'failed', 'expired')",
            name="ck_agent_jobs_status",
        ),
        CheckConstraint(
            "op IN (" + ", ".join(f"'{op}'" for op in OPS) + ")",
            name="ck_agent_jobs_op",
        ),
        # The gateway's "next operation for this server" query.
        Index(
            "ix_agent_jobs_server_queued",
            "server_id",
            "created_at",
            postgresql_where="status = 'queued'",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    server_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("servers.id", ondelete="CASCADE"), nullable=False
    )
    op: Mapped[str] = mapped_column(String(32), nullable=False)
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    sealed_secrets: Mapped[bytes | None] = mapped_column(LargeBinary)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued")
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
