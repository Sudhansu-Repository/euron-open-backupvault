"""API application factory (the dashboard's API). The agent gateway is a separate app:
backupvault/gateway/app.py."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from backupvault import __version__
from backupvault.audit.router import router as audit_router
from backupvault.auth.router import router as auth_router
from backupvault.core.config import Settings, get_settings
from backupvault.core.container import Container
from backupvault.core.db import import_all_models
from backupvault.core.errors import install_error_handlers
from backupvault.core.logs import configure_logging
from backupvault.core.middleware import BodySizeLimitMiddleware, RequestContextMiddleware
from backupvault.core.tracing import configure_tracing
from backupvault.dashboard.router import router as dashboard_router
from backupvault.destinations.router import router as destinations_router
from backupvault.jobs.router import router as jobs_router
from backupvault.keys.router import router as keys_router
from backupvault.notifications.router import router as notifications_router
from backupvault.orgs.router import router as orgs_router
from backupvault.policies.router import router as policies_router
from backupvault.recovery.router import router as recovery_router
from backupvault.resources.router import router as resources_router
from backupvault.restores.router import router as restores_router
from backupvault.runs.router import router as runs_router
from backupvault.servers.router import router as servers_router
from backupvault.system.router import health_router
from backupvault.system.router import router as system_router

DESCRIPTION = """
API of Euron Open BackupVault, a self-hosted backup and disaster recovery platform. We do
not just tell you your data is backed up: we prove you can recover it.

* Sign in with `POST /api/v1/auth/login` and send the session token as
  `Authorization: Bearer <token>` (the dashboard uses an HttpOnly cookie plus the
  `X-BV-CSRF: 1` header on changes instead).
* Servers are registered with `POST /api/v1/servers`, which returns a one-line install
  command. The agent connects out to the separate agent gateway and runs a fixed list of
  signed operations; it encrypts every backup on the server before a byte leaves it.
* A backup job protects one database or file source, writes to one or more destinations,
  and is encrypted under a key whose recovery key you export and prove you hold.
* `GET /api/v1/jobs` returns each job's **Recovery Readiness Score**. A backup that was
  never test-restored is never reported as recoverable.
* A restore is planned first (`POST /api/v1/restores/plan`), then confirmed with the plan's
  hash; overwriting existing data also needs the typed confirmation phrase.
* Secrets (passwords, destination credentials, recovery keys) are sealed at rest and never
  returned.
"""


def create_app(settings: Settings | None = None, container: Container | None = None) -> FastAPI:
    settings = settings or get_settings()
    import_all_models()
    configure_logging(settings.log_level)
    configure_tracing(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.container = container or Container.build(settings)
        try:
            yield
        finally:
            if container is None:
                await app.state.container.close()

    app = FastAPI(
        title="Euron Open BackupVault",
        version=__version__,
        description=DESCRIPTION,
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url=None,
        openapi_url="/openapi.json",
        separate_input_output_schemas=False,
    )
    install_error_handlers(app)
    for router in (
        auth_router,
        orgs_router,
        servers_router,
        resources_router,
        destinations_router,
        keys_router,
        policies_router,
        jobs_router,
        runs_router,
        restores_router,
        recovery_router,
        notifications_router,
        dashboard_router,
        audit_router,
        system_router,
        health_router,
    ):
        app.include_router(router)

    app.add_middleware(GZipMiddleware, minimum_size=2048)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["authorization", "content-type", "x-bv-csrf", "x-request-id"],
        expose_headers=["x-request-id", "retry-after"],
        max_age=600,
    )
    app.add_middleware(BodySizeLimitMiddleware, settings=settings)
    app.add_middleware(RequestContextMiddleware)
    return app
