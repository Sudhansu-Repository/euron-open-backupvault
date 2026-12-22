"""Helpers shared by restores, recovery tests, verification and repair: resolving an artifact
into what an agent needs to open it (destination, object key, data key), choosing an agent
that can reach it, and walking incremental chains."""

from __future__ import annotations

import base64
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backupvault.core.container import Container
from backupvault.core.errors import UnprocessableError
from backupvault.destinations import service as dest_service
from backupvault.destinations.models import Destination
from backupvault.keys import service as keys_service
from backupvault.keys.models import EncryptionKey
from backupvault.runs.models import LIVE_ARTIFACT_STATUSES, BackupArtifact, BackupRun
from backupvault.servers.models import Server


async def chain_for(session: AsyncSession, run: BackupRun) -> list[BackupRun]:
    """The runs a files restore must replay, oldest (the full backup) first."""
    chain = [run]
    seen = {run.id}
    cur = run
    while cur.base_run_id is not None and cur.base_run_id not in seen:
        base = await session.get(BackupRun, cur.base_run_id)
        if base is None:
            raise UnprocessableError(
                "A backup this incremental builds on no longer exists", code="chain_broken"
            )
        chain.append(base)
        seen.add(base.id)
        cur = base
    chain.reverse()
    return chain


async def live_artifacts(session: AsyncSession, run_id: uuid.UUID) -> list[BackupArtifact]:
    rows = await session.scalars(
        select(BackupArtifact).where(
            BackupArtifact.run_id == run_id, BackupArtifact.status.in_(LIVE_ARTIFACT_STATUSES)
        )
    )
    # Verified copies first, then the most recently written.
    return sorted(rows, key=lambda a: (a.status != "verified", -a.created_at.timestamp()))


async def pick_copy(
    session: AsyncSession, run_id: uuid.UUID, prefer_server: uuid.UUID | None = None
) -> BackupArtifact:
    arts = await live_artifacts(session, run_id)
    if not arts:
        raise UnprocessableError(
            "No stored copy of this backup is available to restore from", code="no_copy"
        )
    healthy = {
        d.id
        for d in await session.scalars(
            select(Destination).where(Destination.id.in_([a.destination_id for a in arts]))
        )
        if d.status != "error"
    }
    return sorted(arts, key=lambda a: a.destination_id not in healthy)[0]


async def artifact_ref(
    container: Container, session: AsyncSession, artifact: BackupArtifact
) -> dict[str, Any]:
    """Everything the agent needs to open one artifact. Contains the data key: it only ever
    travels in the sealed part of a signed operation."""
    run = await session.get(BackupRun, artifact.run_id)
    if run is None or run.wrapped_dek is None or run.key_id is None:
        raise UnprocessableError("This backup has no data key recorded", code="no_key")
    key = await session.get(EncryptionKey, run.key_id)
    dest = await session.get(Destination, artifact.destination_id)
    if key is None or dest is None:
        raise UnprocessableError("The key or destination of this backup was removed", code="gone")
    dek = await keys_service.unwrap_for_run(container, key, run.wrapped_dek)
    return {
        "dest": await dest_service.agent_spec(container, dest),
        "key": artifact.object_key,
        "dek": base64.b64encode(dek).decode(),
    }


async def pick_server(
    session: AsyncSession,
    org_id: uuid.UUID,
    preferred: uuid.UUID | None,
    dest: Destination | None = None,
) -> uuid.UUID | None:
    """An online server whose agent can run an operation against ``dest``: the preferred one
    when it is online, otherwise any online server (a local-path destination is only
    reachable from the server it lives on, so there is no fallback for those)."""
    ready = list(
        await session.scalars(
            select(Server)
            .where(Server.org_id == org_id, Server.status == "ready")
            .order_by(Server.name)
        )
    )
    for s in ready:
        if s.id == preferred:
            return s.id
    if dest is not None and dest.kind == "local" and not dest.config.get("shared"):
        return None
    return ready[0].id if ready else None
