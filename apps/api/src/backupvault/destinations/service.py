"""Destinations: where encrypted artifacts live. Credentials are sealed; they are opened
only to build an agent operation, inside the signed envelope."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backupvault.agents import service as agents
from backupvault.audit.service import record
from backupvault.core.container import Container
from backupvault.core.errors import ConflictError, UnprocessableError
from backupvault.core.scope import ScopedRepository
from backupvault.destinations.models import Destination
from backupvault.destinations.schemas import (
    SECRET_FIELDS,
    DestinationCreate,
    DestinationOut,
    DestinationUpdate,
    normalize,
)
from backupvault.jobs.models import JobDestination
from backupvault.notifications import service as notify
from backupvault.orgs.access import Member
from backupvault.runs.models import LIVE_ARTIFACT_STATUSES, BackupArtifact
from backupvault.servers.models import Server
from backupvault.servers.repository import ServerRepository


class DestinationRepository(ScopedRepository[Destination]):
    model = Destination
    noun = "Destination"


def _ctx(dest_id: uuid.UUID) -> str:
    return f"destination:{dest_id}"


async def open_secrets(container: Container, d: Destination) -> dict[str, str]:
    if not d.secrets_sealed:
        return {}
    return dict(json.loads(await container.sealer.open(d.secrets_sealed, _ctx(d.id))))


async def agent_spec(container: Container, d: Destination) -> dict[str, Any]:
    """The destination as an agent needs it, credentials included (sent sealed only)."""
    return {
        "id": str(d.id),
        "kind": d.kind,
        "config": dict(d.config),
        "secrets": await open_secrets(container, d),
    }


def public_spec(d: Destination) -> dict[str, Any]:
    """The same without credentials, for the readable part of an operation."""
    return {"id": str(d.id), "kind": d.kind}


async def _out(session: AsyncSession, m: Member, rows: list[Destination]) -> list[DestinationOut]:
    ids = [d.id for d in rows]
    usage = {
        k: (int(b or 0), int(n))
        for k, b, n in (
            await session.execute(
                select(
                    BackupArtifact.destination_id,
                    func.sum(BackupArtifact.size_bytes),
                    func.count(),
                )
                .where(
                    BackupArtifact.org_id == m.org_id,
                    BackupArtifact.destination_id.in_(ids),
                    BackupArtifact.status.in_(LIVE_ARTIFACT_STATUSES),
                )
                .group_by(BackupArtifact.destination_id)
            )
        ).tuples()
    }
    jobs = {
        k: int(v)
        for k, v in (
            await session.execute(
                select(JobDestination.destination_id, func.count())
                .where(JobDestination.org_id == m.org_id, JobDestination.destination_id.in_(ids))
                .group_by(JobDestination.destination_id)
            )
        ).tuples()
    }
    out = []
    for d in rows:
        secrets_set = sorted(SECRET_FIELDS[d.kind]) if d.secrets_sealed else []
        used, n = usage.get(d.id, (0, 0))
        out.append(
            DestinationOut(
                id=d.id,
                org_id=d.org_id,
                name=d.name,
                kind=d.kind,
                config=d.config,
                secrets_set=secrets_set,
                status=d.status,
                status_detail=d.status_detail,
                latency_ms=d.latency_ms,
                free_bytes=d.free_bytes,
                checked_at=d.checked_at,
                used_bytes=used,
                artifacts=n,
                jobs=jobs.get(d.id, 0),
                created_at=d.created_at,
            )
        )
    return out


async def list_out(session: AsyncSession, m: Member) -> list[DestinationOut]:
    rows = await DestinationRepository(session, m.scope).all(order_by=[Destination.name])
    return await _out(session, m, rows)


async def get_out(session: AsyncSession, m: Member, did: uuid.UUID) -> DestinationOut:
    d = await DestinationRepository(session, m.scope).require(did)
    return (await _out(session, m, [d]))[0]


async def create(
    container: Container, session: AsyncSession, m: Member, body: DestinationCreate
) -> Destination:
    m.require("admin", "Adding a destination")
    repo = DestinationRepository(session, m.scope)
    if await repo.all(Destination.name == body.name):
        raise ConflictError("A destination with this name already exists", code="name_taken")
    d = Destination(
        id=uuid.uuid4(), name=body.name, kind=body.kind, config=body.config, created_by=m.user_id
    )
    if body.secrets:
        d.secrets_sealed = await container.sealer.seal(json.dumps(body.secrets), _ctx(d.id))
    repo.add(d)
    record(
        session,
        m.actor,
        "destination.created",
        target_type="destination",
        target_id=d.id,
        org_id=m.org_id,
        name=d.name,
        kind=d.kind,
    )
    await session.commit()
    return d


async def update(
    container: Container, session: AsyncSession, m: Member, did: uuid.UUID, body: DestinationUpdate
) -> None:
    m.require("admin", "Editing a destination")
    d = await DestinationRepository(session, m.scope).require(did)
    changed: list[str] = []
    if body.name and body.name != d.name:
        d.name = body.name
        changed.append("name")
    if body.config is not None:
        merged = normalize(d.kind, {**d.config, **body.config}, {})
        if merged != d.config:
            d.config = merged
            changed.append("config")
    if body.secrets:
        current = await open_secrets(container, d)
        current.update({k: v for k, v in body.secrets.items() if k in SECRET_FIELDS[d.kind] and v})
        d.secrets_sealed = await container.sealer.seal(json.dumps(current), _ctx(d.id))
        changed.append("secrets")
    d.status, d.status_detail = "unknown", "Settings changed: test the connection again"
    record(
        session,
        m.actor,
        "destination.updated",
        target_type="destination",
        target_id=d.id,
        org_id=m.org_id,
        fields=changed,
    )
    await session.commit()


async def delete(session: AsyncSession, m: Member, did: uuid.UUID) -> None:
    m.require("admin", "Removing a destination")
    repo = DestinationRepository(session, m.scope)
    d = await repo.require(did)
    if (await _out(session, m, [d]))[0].artifacts or (await _out(session, m, [d]))[0].jobs:
        raise ConflictError(
            "Backup jobs or stored backups still use this destination", code="in_use"
        )
    record(
        session,
        m.actor,
        "destination.deleted",
        target_type="destination",
        target_id=d.id,
        org_id=m.org_id,
        name=d.name,
    )
    await repo.delete(d)
    await session.commit()


async def _any_ready_server(
    session: AsyncSession, m: Member, server_id: uuid.UUID | None
) -> Server:
    repo = ServerRepository(session, m.scope)
    if server_id is not None:
        s = await repo.require(server_id)
        if s.status == "ready":
            return s
        raise UnprocessableError("That server's agent is not online", code="server_offline")
    servers = await repo.all(Server.status == "ready", order_by=[Server.name])
    if not servers:
        raise UnprocessableError(
            "Testing a destination needs an online server: install an agent first",
            code="no_agent_online",
        )
    return servers[0]


async def check(
    container: Container,
    session: AsyncSession,
    m: Member,
    did: uuid.UUID,
    server_id: uuid.UUID | None = None,
) -> DestinationOut:
    """Write, read back and delete a probe object through an agent. A first SFTP test pins
    the host key it saw (trust on first use), so later operations refuse a changed key."""
    m.require("admin", "Testing a destination")
    d = await DestinationRepository(session, m.scope).require(did)
    server = await _any_ready_server(session, m, server_id)
    spec = await agent_spec(container, d)
    await session.commit()
    result = await agents.run(
        container,
        m.scope,
        server.id,
        "dest.check",
        {"dest": public_spec(d)},
        secrets={"dest": spec},
        timeout_s=90,
    )
    d = await DestinationRepository(session, m.scope).require(did)
    probe = result.result or {}
    d.checked_at = datetime.now(UTC)
    if result.ok:
        d.status, d.status_detail = "ok", f"Reachable from {server.name}, writable and readable"
        d.latency_ms = int(probe.get("latency_ms") or 0)
        was_free = d.free_bytes
        d.free_bytes = int(probe["free_bytes"]) if probe.get("free_bytes") else None
        limit = container.settings.capacity_warn_free_bytes
        if (
            d.free_bytes is not None
            and d.free_bytes < limit
            and (was_free is None or was_free >= limit)
        ):
            # Once per crossing, not on every test of a destination that stays low.
            notify.emit(
                session,
                m.org_id,
                "capacity.warning",
                f"Destination '{d.name}' is nearly full",
                {"destination": d.name, "free_bytes": d.free_bytes, "threshold_bytes": limit},
            )
        if d.kind == "sftp" and probe.get("host_key") and not d.config.get("host_key"):
            d.config = {**d.config, "host_key": probe["host_key"]}
            record(
                session,
                m.actor,
                "destination.host_key_pinned",
                target_type="destination",
                target_id=d.id,
                org_id=m.org_id,
                fingerprint=probe["host_key"],
            )
    else:
        d.status, d.status_detail = "error", (result.error or "The test failed")[:500]
    record(
        session,
        m.actor,
        "destination.checked",
        target_type="destination",
        target_id=d.id,
        org_id=m.org_id,
        status=d.status,
        from_server=server.name,
    )
    await session.commit()
    return await get_out(session, m, did)
