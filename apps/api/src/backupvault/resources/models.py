"""What is protected: database connections and file sources, each reached by one server's
agent. Passwords are sealed; the API never returns them."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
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

ENGINES = ("postgresql", "mysql", "mariadb", "sqlite")
CHECK_STATUSES = ("unknown", "ok", "error")


class DbConnection(TimestampMixin, Base):
    __tablename__ = "db_connections"
    __noun__ = "Database connection"
    __table_args__ = (
        UniqueConstraint("org_id", "name", name="uq_db_connections_org_name"),
        CheckConstraint(
            "engine IN ('postgresql', 'mysql', 'mariadb', 'sqlite')",
            name="ck_db_connections_engine",
        ),
        CheckConstraint("status IN ('unknown', 'ok', 'error')", name="ck_db_connections_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    server_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("servers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    engine: Mapped[str] = mapped_column(String(16), nullable=False)
    host: Mapped[str] = mapped_column(String(253), nullable=False, default="")
    port: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    database: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    username: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    path: Mapped[str] = mapped_column(String(1024), nullable=False, default="")
    tls: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    password_sealed: Mapped[bytes | None] = mapped_column(LargeBinary)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="unknown")
    status_detail: Mapped[str] = mapped_column(Text, nullable=False, default="")
    server_version: Mapped[str | None] = mapped_column(String(64))
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    table_count: Mapped[int | None] = mapped_column(Integer)
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class FileSource(TimestampMixin, Base):
    __tablename__ = "file_sources"
    __noun__ = "File source"
    __table_args__ = (UniqueConstraint("org_id", "name", name="uq_file_sources_org_name"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    server_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("servers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    paths: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    include: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    exclude: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    follow_symlinks: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


__all__ = ["CHECK_STATUSES", "ENGINES", "DbConnection", "FileSource"]
