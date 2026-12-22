"""The agent gateway: the only HTTP surface agents talk to, served as its own app on its own
port (``backupvault gateway``).

Agents connect out; nothing ever connects to an agent. Every call but enrollment, the
install script and the binary download carries the agent's secret (``Authorization:
Bearer bva_...``), which resolves to exactly one server. An agent can only fetch the
operations queued for its own server and only complete operations that were delivered to
it. There is no endpoint that accepts a command, a script or a free-form operation from
anyone.
"""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

import orjson
from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import Field

from backupvault.agents import service as agents
from backupvault.agents.signing import signer
from backupvault.audit.service import Actor, record
from backupvault.core import metrics, queue
from backupvault.core.deps import ContainerDep, SessionDep, client_ip
from backupvault.core.errors import AuthenticationError, NotFoundError, RateLimitedError
from backupvault.core.kv import limit
from backupvault.core.schemas import ApiModel
from backupvault.core.scope import OrgScope
from backupvault.core.security import new_prefixed_secret, token_hash
from backupvault.servers import scripts
from backupvault.servers.models import ServerAgent
from backupvault.servers.repository import ServerRepository, agent_by_enrollment, agent_by_secret

router = APIRouter(prefix="/agent/v1", tags=["agent gateway"])
PLATFORMS = ("linux-amd64", "linux-arm64")


class EnrollIn(ApiModel):
    enrollment_token: str = Field(min_length=10, max_length=200)
    hostname: str = Field("", max_length=253)
    version: str = Field("", max_length=32)
    os: str = Field("", max_length=64)
    arch: str = Field("", max_length=32)
    docker_version: str = Field("", max_length=64)


class EnrollOut(ApiModel):
    agent_id: uuid.UUID
    agent_secret: str = Field(description="Returned once; the agent stores it 0600")
    server_id: uuid.UUID
    signing_key: str = Field(
        description="Ed25519 public key (base64) every operation is signed with"
    )
    heartbeat_s: int
    poll_wait_s: int


class HeartbeatIn(ApiModel):
    version: str = Field("", max_length=32)
    hostname: str = Field("", max_length=253)
    docker: dict[str, Any] = Field(default_factory=dict)
    containers: int = Field(0, ge=0, le=100_000)
    tools: dict[str, bool] = Field(default_factory=dict, max_length=32)


class ResultIn(ApiModel):
    ok: bool
    result: dict[str, Any] = Field(default_factory=dict)
    error: str | None = Field(None, max_length=20_000)


class AgentIdentity:
    def __init__(self, agent: ServerAgent) -> None:
        self.agent_id = agent.id
        self.server_id = agent.server_id
        self.scope = OrgScope(agent.org_id)


async def authenticated_agent(request: Request, session: SessionDep) -> AgentIdentity:
    header = request.headers.get("authorization", "")
    secret = header[7:].strip() if header.lower().startswith("bearer ") else ""
    agent_id = request.headers.get("x-backupvault-agent", "")
    try:
        agent_uuid = uuid.UUID(agent_id)
    except ValueError:
        agent_uuid = None
    agent = (
        await agent_by_secret(session, agent_uuid, token_hash(secret))
        if secret.startswith("bva_") and agent_uuid
        else None
    )
    if agent is None:
        metrics.AGENT_REQUESTS.labels(request.url.path.rsplit("/", 1)[-1], "unauthenticated").inc()
        raise AuthenticationError(
            "Unknown or revoked agent credential", code="agent_unauthenticated"
        )
    return AgentIdentity(agent)


Agent = Annotated[AgentIdentity, Depends(authenticated_agent)]


@router.get("/install.sh", response_class=PlainTextResponse, summary="The one-line installer")
async def install_sh(
    container: ContainerDep, session: SessionDep, token: str = Query(min_length=10, max_length=200)
) -> PlainTextResponse:
    agent = await agent_by_enrollment(session, token_hash(token))
    server_id = agent.server_id if agent is not None else None
    # Release the row lock at once: this only reads the token, it does not consume it.
    await session.rollback()
    if server_id is None:
        raise NotFoundError("This install link expired or was already used. Create a new one")
    body = scripts.install_script(
        gateway_url=container.settings.agent_gateway_url,
        enrollment_token=token,
        server_id=str(server_id),
    )
    return PlainTextResponse(
        body, media_type="text/x-shellscript", headers={"cache-control": "no-store"}
    )


@router.get("/download/{platform}", summary="The agent binary (open source, no secret inside)")
async def download(platform: str, container: ContainerDep) -> FileResponse:
    if platform not in PLATFORMS:
        raise NotFoundError("Unknown platform. Use linux-amd64 or linux-arm64")
    path = Path(container.settings.agent_binaries_dir) / f"backupvault-agent-{platform}"
    if not path.is_file():
        raise NotFoundError("This agent binary is not bundled with this installation")
    return FileResponse(path, media_type="application/octet-stream", filename=path.name)


@router.post(
    "/enroll",
    response_model=EnrollOut,
    summary="Trade a one-time enrollment token for an agent credential",
)
async def enroll(
    body: EnrollIn, request: Request, container: ContainerDep, session: SessionDep
) -> EnrollOut:
    decision = await limit(
        container.kv, f"enroll:{client_ip(request)}", container.settings.enroll_rpm_per_ip
    )
    if not decision.allowed:
        raise RateLimitedError(
            "Too many enrollment attempts", headers={"retry-after": str(decision.retry_after_s)}
        )
    agent = await agent_by_enrollment(session, token_hash(body.enrollment_token))
    if agent is None:
        metrics.AGENT_REQUESTS.labels("enroll", "refused").inc()
        raise AuthenticationError(
            "The enrollment token is invalid, used or expired", code="enrollment_refused"
        )
    secret, hashed = new_prefixed_secret("bva_")
    now = datetime.now(UTC)
    agent.secret_hash = hashed
    agent.enrollment_token_hash = None
    agent.enrollment_expires_at = None
    agent.enrolled_at = now
    agent.last_seen_at = now
    agent.version = body.version[:32] or None
    agent.hostname = body.hostname[:253] or None
    scope = OrgScope(agent.org_id)
    server = await ServerRepository(session, scope).require(agent.server_id)
    server.last_seen_at = now
    server.status, server.status_detail = "ready", "Agent enrolled"
    server.hostname = body.hostname[:253] or server.hostname
    server.agent_version = body.version[:32] or server.agent_version
    server.os_name = body.os[:120] or server.os_name
    server.arch = body.arch[:32] or server.arch
    if body.docker_version:
        server.docker_version = body.docker_version[:64]
    record(
        session,
        Actor(None, f"agent:{agent.id}", "agent", client_ip(request)),
        "agent.enrolled",
        target_type="server",
        target_id=server.id,
        org_id=scope.org_id,
        hostname=body.hostname,
        version=body.version,
    )
    agent_id, server_id = agent.id, server.id
    await session.commit()
    key = await signer(container, session)
    metrics.AGENT_REQUESTS.labels("enroll", "ok").inc()
    return EnrollOut(
        agent_id=agent_id,
        agent_secret=secret,
        server_id=server_id,
        signing_key=key.public_b64,
        heartbeat_s=container.settings.agent_heartbeat_s,
        poll_wait_s=container.settings.agent_poll_wait_s,
    )


@router.post("/heartbeat", summary="Liveness and what the server's Docker reports")
async def heartbeat(
    body: HeartbeatIn, me: Agent, session: SessionDep, container: ContainerDep
) -> dict[str, int]:
    now = datetime.now(UTC)
    server = await ServerRepository(session, me.scope).require(me.server_id)
    agent = await session.get(ServerAgent, me.agent_id)
    if agent is not None:
        agent.last_seen_at = now
        agent.version = body.version[:32] or agent.version
        agent.hostname = body.hostname[:253] or agent.hostname
    server.last_seen_at = now
    server.agent_version = body.version[:32] or server.agent_version
    server.hostname = body.hostname[:253] or server.hostname
    server.last_health = {
        **body.docker,
        "containers": body.containers,
        "checked_at": now.isoformat(),
    }
    if body.tools:
        server.tools = body.tools
    if body.docker.get("server_version"):
        server.docker_version = str(body.docker["server_version"])[:64]
    if server.status in ("offline", "pending"):
        server.status, server.status_detail = "ready", "Agent is online"
    await session.commit()
    metrics.AGENT_REQUESTS.labels("heartbeat", "ok").inc()
    return {"heartbeat_s": container.settings.agent_heartbeat_s}


@router.get("/jobs/next", summary="Long-poll for the next operation for this server (signed)")
async def next_job(
    me: Agent,
    session: SessionDep,
    container: ContainerDep,
    wait: int = Query(25, ge=0, le=60),
) -> Response:
    deadline = time.monotonic() + min(wait, container.settings.agent_poll_wait_s)
    while True:
        job = await agents.claim_next(session, me.scope, me.server_id)
        if job is not None:
            envelope = await agents.envelope(container, session, job)
            metrics.AGENT_REQUESTS.labels("next", "job").inc()
            return Response(content=orjson.dumps(envelope), media_type="application/json")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            metrics.AGENT_REQUESTS.labels("next", "empty").inc()
            return Response(status_code=204)
        await session.rollback()
        await queue.wait(container.redis, queue.agent_channel(me.server_id), min(remaining, 5.0))


@router.post("/jobs/{job_id}/result", summary="Report an operation's outcome")
async def job_result(
    job_id: uuid.UUID, body: ResultIn, me: Agent, session: SessionDep, container: ContainerDep
) -> dict[str, bool]:
    done = await agents.complete(
        container,
        session,
        me.scope,
        me.server_id,
        job_id,
        ok=body.ok,
        result=body.result,
        error=body.error,
    )
    if not done:
        raise NotFoundError("No delivered operation with this id for this server")
    metrics.AGENT_REQUESTS.labels("result", "ok" if body.ok else "failed").inc()
    return {"accepted": True}
