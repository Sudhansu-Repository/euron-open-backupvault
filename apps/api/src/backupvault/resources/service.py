"""Database connections and file sources: what BackupVault protects."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backupvault.agents import service as agents
from backupvault.audit.service import record
from backupvault.core.container import Container
from backupvault.core.errors import ConflictError
from backupvault.core.scope import ScopedRepository
from backupvault.jobs.models import BackupJob
from backupvault.orgs.access import Member
from backupvault.resources.models import DbConnection, FileSource
from backupvault.resources.schemas import (
    ConnectionCreate,
    ConnectionOut,
    ConnectionUpdate,
    SourceCreate,
    SourceOut,
    SourceUpdate,
)
from backupvault.servers.repository import ServerRepository


class ConnectionRepository(ScopedRepository[DbConnection]):
    model = DbConnection
    noun = "Database connection"


class SourceRepository(ScopedRepository[FileSource]):
    model = FileSource
    noun = "File source"


def _ctx(conn_id: uuid.UUID) -> str:
    return f"db_connection:{conn_id}"


async def _server_names(session: AsyncSession, m: Member) -> dict[uuid.UUID, str]:
    rows = await ServerRepository(session, m.scope).all()
    return {s.id: s.name for s in rows}


async def _job_counts(session: AsyncSession, m: Member, column: Any) -> dict[uuid.UUID, int]:
    rows = await session.execute(
        select(column, func.count())
        .where(BackupJob.org_id == m.org_id, column.is_not(None))
        .group_by(column)
    )
    return {k: int(v) for k, v in rows.tuples()}


def _conn_out(c: DbConnection, servers: dict[uuid.UUID, str], jobs: int) -> ConnectionOut:
    return ConnectionOut(
        id=c.id,
        org_id=c.org_id,
        server_id=c.server_id,
        server_name=servers.get(c.server_id, "?"),
        name=c.name,
        engine=c.engine,
        host=c.host,
        port=c.port,
        database=c.database,
        username=c.username,
        path=c.path,
        tls=c.tls,
        has_password=c.password_sealed is not None,
        status=c.status,
        status_detail=c.status_detail,
        server_version=c.server_version,
        size_bytes=c.size_bytes,
        table_count=c.table_count,
        checked_at=c.checked_at,
        jobs=jobs,
        created_at=c.created_at,
    )


async def list_connections(session: AsyncSession, m: Member) -> list[ConnectionOut]:
    rows = await ConnectionRepository(session, m.scope).all(order_by=[DbConnection.name])
    servers, jobs = (
        await _server_names(session, m),
        await _job_counts(session, m, BackupJob.connection_id),
    )
    return [_conn_out(c, servers, jobs.get(c.id, 0)) for c in rows]


async def get_connection_out(session: AsyncSession, m: Member, cid: uuid.UUID) -> ConnectionOut:
    c = await ConnectionRepository(session, m.scope).require(cid)
    jobs = await _job_counts(session, m, BackupJob.connection_id)
    return _conn_out(c, await _server_names(session, m), jobs.get(c.id, 0))


async def agent_connection(container: Container, c: DbConnection) -> dict[str, Any]:
    """The connection as the agent needs it, password included (only ever sent sealed)."""
    password = ""
    if c.password_sealed:
        password = await container.sealer.open(c.password_sealed, _ctx(c.id))
    return {
        "engine": c.engine,
        "host": c.host,
        "port": c.port,
        "database": c.database,
        "username": c.username,
        "password": password,
        "path": c.path,
        "tls": c.tls,
    }


async def create_connection(
    container: Container, session: AsyncSession, m: Member, body: ConnectionCreate
) -> DbConnection:
    m.require("operator", "Connecting a database")
    await ServerRepository(session, m.scope).require(body.server_id)
    repo = ConnectionRepository(session, m.scope)
    if await repo.all(DbConnection.name == body.name):
        raise ConflictError("A connection with this name already exists", code="name_taken")
    c = DbConnection(
        id=uuid.uuid4(),
        server_id=body.server_id,
        name=body.name,
        engine=body.engine,
        host=body.host,
        port=body.port,
        database=body.database,
        username=body.username,
        path=body.path,
        tls=body.tls,
        created_by=m.user_id,
    )
    if body.password:
        c.password_sealed = await container.sealer.seal(body.password, _ctx(c.id))
    repo.add(c)
    record(
        session,
        m.actor,
        "connection.created",
        target_type="connection",
        target_id=c.id,
        org_id=m.org_id,
        name=c.name,
        engine=c.engine,
    )
    await session.commit()
    return c


async def update_connection(
    container: Container, session: AsyncSession, m: Member, cid: uuid.UUID, body: ConnectionUpdate
) -> None:
    m.require("operator", "Editing a connection")
    repo = ConnectionRepository(session, m.scope)
    c = await repo.require(cid)
    changed: list[str] = []
    for field in ("name", "host", "port", "database", "username", "path", "tls"):
        value = getattr(body, field)
        if value is not None and value != getattr(c, field):
            setattr(c, field, value)
            changed.append(field)
    if body.password is not None:
        c.password_sealed = (
            await container.sealer.seal(body.password, _ctx(c.id)) if body.password else None
        )
        changed.append("password")
    c.status, c.status_detail = "unknown", "Settings changed: check the connection again"
    record(
        session,
        m.actor,
        "connection.updated",
        target_type="connection",
        target_id=c.id,
        org_id=m.org_id,
        fields=changed,
    )
    await session.commit()


async def check_connection(
    container: Container, session: AsyncSession, m: Member, cid: uuid.UUID
) -> ConnectionOut:
    m.require("operator", "Checking a connection")
    c = await ConnectionRepository(session, m.scope).require(cid)
    server = await ServerRepository(session, m.scope).require(c.server_id)
    full = await agent_connection(container, c)
    await session.commit()
    if server.status != "ready":
        c.status, c.status_detail = "error", "The server's agent is not online"
    else:
        result = await agents.run(
            container,
            m.scope,
            c.server_id,
            "db.check",
            {"connection": {"engine": c.engine, "database": c.database}},
            secrets={"connection": full},
            timeout_s=60,
        )
        c = await ConnectionRepository(session, m.scope).require(cid)
        if result.ok:
            c.status, c.status_detail = "ok", "Connected"
            c.server_version = str(result.result.get("version", ""))[:64] or None
            c.size_bytes = int(result.result.get("size_bytes") or 0)
            c.table_count = int(result.result.get("tables") or 0)
        else:
            c.status, c.status_detail = "error", (result.error or "The check failed")[:500]
    c.checked_at = datetime.now(UTC)
    record(
        session,
        m.actor,
        "connection.checked",
        target_type="connection",
        target_id=c.id,
        org_id=m.org_id,
        status=c.status,
    )
    await session.commit()
    return await get_connection_out(session, m, cid)


async def delete_connection(session: AsyncSession, m: Member, cid: uuid.UUID) -> None:
    m.require("operator", "Deleting a connection")
    repo = ConnectionRepository(session, m.scope)
    c = await repo.require(cid)
    if (await _job_counts(session, m, BackupJob.connection_id)).get(c.id):
        raise ConflictError("Backup jobs still use this connection", code="in_use")
    record(
        session,
        m.actor,
        "connection.deleted",
        target_type="connection",
        target_id=c.id,
        org_id=m.org_id,
        name=c.name,
    )
    await repo.delete(c)
    await session.commit()


# --- file sources -----------------------------------------------------------------------


def _src_out(s: FileSource, servers: dict[uuid.UUID, str], jobs: int) -> SourceOut:
    return SourceOut(
        id=s.id,
        org_id=s.org_id,
        server_id=s.server_id,
        server_name=servers.get(s.server_id, "?"),
        name=s.name,
        paths=s.paths,
        include=s.include,
        exclude=s.exclude,
        follow_symlinks=s.follow_symlinks,
        jobs=jobs,
        created_at=s.created_at,
    )


async def list_sources(session: AsyncSession, m: Member) -> list[SourceOut]:
    rows = await SourceRepository(session, m.scope).all(order_by=[FileSource.name])
    servers, jobs = (
        await _server_names(session, m),
        await _job_counts(session, m, BackupJob.source_id),
    )
    return [_src_out(s, servers, jobs.get(s.id, 0)) for s in rows]


async def get_source_out(session: AsyncSession, m: Member, sid: uuid.UUID) -> SourceOut:
    s = await SourceRepository(session, m.scope).require(sid)
    jobs = await _job_counts(session, m, BackupJob.source_id)
    return _src_out(s, await _server_names(session, m), jobs.get(s.id, 0))


async def create_source(session: AsyncSession, m: Member, body: SourceCreate) -> FileSource:
    m.require("operator", "Adding a file source")
    await ServerRepository(session, m.scope).require(body.server_id)
    repo = SourceRepository(session, m.scope)
    if await repo.all(FileSource.name == body.name):
        raise ConflictError("A source with this name already exists", code="name_taken")
    s = repo.add(
        FileSource(
            server_id=body.server_id,
            name=body.name,
            paths=body.paths,
            include=body.include,
            exclude=body.exclude,
            follow_symlinks=body.follow_symlinks,
            created_by=m.user_id,
        )
    )
    await session.flush()
    record(
        session,
        m.actor,
        "source.created",
        target_type="source",
        target_id=s.id,
        org_id=m.org_id,
        name=s.name,
        paths=s.paths,
    )
    await session.commit()
    return s


async def update_source(
    session: AsyncSession, m: Member, sid: uuid.UUID, body: SourceUpdate
) -> None:
    m.require("operator", "Editing a file source")
    s = await SourceRepository(session, m.scope).require(sid)
    changed = []
    for field in ("name", "paths", "include", "exclude", "follow_symlinks"):
        value = getattr(body, field)
        if value is not None and value != getattr(s, field):
            setattr(s, field, value)
            changed.append(field)
    record(
        session,
        m.actor,
        "source.updated",
        target_type="source",
        target_id=s.id,
        org_id=m.org_id,
        fields=changed,
    )
    await session.commit()


async def delete_source(session: AsyncSession, m: Member, sid: uuid.UUID) -> None:
    m.require("operator", "Deleting a file source")
    repo = SourceRepository(session, m.scope)
    s = await repo.require(sid)
    if (await _job_counts(session, m, BackupJob.source_id)).get(s.id):
        raise ConflictError("Backup jobs still use this source", code="in_use")
    record(
        session,
        m.actor,
        "source.deleted",
        target_type="source",
        target_id=s.id,
        org_id=m.org_id,
        name=s.name,
    )
    await repo.delete(s)
    await session.commit()
