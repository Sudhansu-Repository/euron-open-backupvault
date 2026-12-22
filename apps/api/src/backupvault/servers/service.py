"""Servers and their agents: creating them, issuing the one-time installer command and
keeping the dashboard's view of them honest."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from backupvault.audit.service import record
from backupvault.core.container import Container
from backupvault.core.errors import ConflictError
from backupvault.core.security import new_prefixed_secret
from backupvault.orgs.access import Member
from backupvault.servers.models import Server, ServerAgent
from backupvault.servers.repository import AgentRepository, ServerRepository
from backupvault.servers.schemas import InstallCommand, ServerCreate, ServerOut, ServerUpdate


def to_out(s: Server, agent: ServerAgent | None, jobs: int) -> ServerOut:
    now = datetime.now(UTC)
    return ServerOut(
        id=s.id,
        org_id=s.org_id,
        name=s.name,
        status=s.status,
        status_detail=s.status_detail,
        hostname=s.hostname,
        os_name=s.os_name,
        arch=s.arch,
        agent_version=s.agent_version,
        docker_version=s.docker_version,
        tools=s.tools or {},
        scratch_free_bytes=s.scratch_free_bytes,
        labels=s.labels or [],
        last_seen_at=s.last_seen_at,
        enrolled=bool(agent and agent.enrolled_at),
        enrollment_pending=bool(
            agent
            and agent.enrollment_token_hash
            and agent.enrollment_expires_at
            and agent.enrollment_expires_at > now
        ),
        jobs=jobs,
        created_at=s.created_at,
    )


async def list_out(session: AsyncSession, m: Member) -> list[ServerOut]:
    servers = await ServerRepository(session, m.scope).all(order_by=[Server.name])
    ids = [s.id for s in servers]
    agents = await AgentRepository(session, m.scope).for_servers(ids)
    counts = await ServerRepository(session, m.scope).job_counts(ids)
    return [to_out(s, agents.get(s.id), counts.get(s.id, 0)) for s in servers]


async def get_out(session: AsyncSession, m: Member, server_id: uuid.UUID) -> ServerOut:
    repo = ServerRepository(session, m.scope)
    s = await repo.require(server_id)
    agent = await AgentRepository(session, m.scope).for_server(server_id)
    return to_out(s, agent, (await repo.job_counts([server_id])).get(server_id, 0))


async def create(
    container: Container, session: AsyncSession, m: Member, body: ServerCreate
) -> tuple[Server, InstallCommand]:
    m.require("admin", "Registering a server")
    repo = ServerRepository(session, m.scope)
    if await repo.by_name(body.name):
        raise ConflictError("A server with this name already exists", code="name_taken")
    server = repo.add(
        Server(name=body.name, labels=body.labels, status="pending", created_by=m.user_id)
    )
    await session.flush()
    command = await _issue_enrollment(container, session, m, server, new=True)
    record(
        session,
        m.actor,
        "server.created",
        target_type="server",
        target_id=server.id,
        org_id=m.org_id,
        name=server.name,
    )
    await session.commit()
    return server, command


async def _issue_enrollment(
    container: Container, session: AsyncSession, m: Member, server: Server, *, new: bool
) -> InstallCommand:
    s = container.settings
    token, hashed = new_prefixed_secret("bve_")
    expires = datetime.now(UTC) + timedelta(seconds=s.agent_enrollment_ttl_s)
    agents = AgentRepository(session, m.scope)
    agent = None if new else await agents.for_server(server.id)
    if agent is None:
        agent = agents.add(ServerAgent(server_id=server.id))
    # A new enrollment revokes the old credential: the old agent is refused from now on.
    agent.enrollment_token_hash, agent.enrollment_expires_at = hashed, expires
    agent.secret_hash, agent.enrolled_at = None, None
    if not new:
        server.status, server.status_detail = "pending", "Waiting for the agent to enroll"
    url = f"{s.agent_gateway_url.rstrip('/')}/agent/v1/install.sh?token={token}"
    return InstallCommand(
        command=f'curl -fsSL "{url}" | sudo sh',
        expires_at=expires,
        note="Run this as root on the server. It is valid once and expires "
        f"in {s.agent_enrollment_ttl_s // 60} minutes.",
    )


async def reenroll(
    container: Container, session: AsyncSession, m: Member, server_id: uuid.UUID
) -> InstallCommand:
    m.require("admin", "Re-enrolling an agent")
    server = await ServerRepository(session, m.scope).require(server_id)
    command = await _issue_enrollment(container, session, m, server, new=False)
    record(
        session,
        m.actor,
        "server.reenrolled",
        target_type="server",
        target_id=server.id,
        org_id=m.org_id,
    )
    await session.commit()
    return command


async def update(
    session: AsyncSession, m: Member, server_id: uuid.UUID, body: ServerUpdate
) -> None:
    m.require("admin", "Editing a server")
    repo = ServerRepository(session, m.scope)
    s = await repo.require(server_id)
    changes: dict[str, Any] = {}
    if body.name is not None and body.name != s.name:
        other = await repo.by_name(body.name)
        if other and other.id != s.id:
            raise ConflictError("A server with this name already exists", code="name_taken")
        s.name = body.name
        changes["name"] = body.name
    if body.labels is not None:
        s.labels = body.labels
        changes["labels"] = body.labels
    record(
        session,
        m.actor,
        "server.updated",
        target_type="server",
        target_id=s.id,
        org_id=m.org_id,
        **changes,
    )
    await session.commit()


async def delete(session: AsyncSession, m: Member, server_id: uuid.UUID) -> None:
    m.require("admin", "Removing a server")
    repo = ServerRepository(session, m.scope)
    s = await repo.require(server_id)
    if (await repo.job_counts([s.id])).get(s.id, 0):
        raise ConflictError(
            "This server still has backup jobs. Delete or move them first", code="server_in_use"
        )
    record(
        session,
        m.actor,
        "server.deleted",
        target_type="server",
        target_id=s.id,
        org_id=m.org_id,
        name=s.name,
    )
    await repo.delete(s)
    await session.commit()
