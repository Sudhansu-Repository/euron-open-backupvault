"""Servers an organization protects, and the agent each one runs.

A server is registered by creating it and running the one-line installer on the machine:
the installer enrolls an agent with a one-time token. After that everything goes through
the agent, which only ever connects out to the agent gateway.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from backupvault.core.db import Base, TimestampMixin, new_id

SERVER_STATUSES = ("pending", "ready", "offline")


class Server(TimestampMixin, Base):
    __tablename__ = "servers"
    __noun__ = "Server"
    __table_args__ = (
        UniqueConstraint("org_id", "name", name="uq_servers_org_name"),
        CheckConstraint("status IN ('pending', 'ready', 'offline')", name="ck_servers_status"),
        Index("ix_servers_org_created", "org_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    status_detail: Mapped[str] = mapped_column(Text, nullable=False, default="")
    hostname: Mapped[str | None] = mapped_column(String(253))
    os_name: Mapped[str | None] = mapped_column(String(120))
    arch: Mapped[str | None] = mapped_column(String(32))
    agent_version: Mapped[str | None] = mapped_column(String(32))
    docker_version: Mapped[str | None] = mapped_column(String(64))
    tools: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    scratch_free_bytes: Mapped[int | None] = mapped_column(BigInteger)
    labels: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_health: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class ServerAgent(Base):
    """The agent credential for one server. Only hashes are stored: the enrollment token
    (one use, short lived, handed to the installer) and the agent secret (issued at
    enrollment, sent by the agent on every call)."""

    __tablename__ = "server_agents"
    __noun__ = "Agent"
    __table_args__ = (Index("ix_server_agents_secret", "secret_hash", unique=True),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    server_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("servers.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    enrollment_token_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    enrollment_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    secret_hash: Mapped[str | None] = mapped_column(String(64))
    enrolled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[str | None] = mapped_column(String(32))
    hostname: Mapped[str | None] = mapped_column(String(253))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
