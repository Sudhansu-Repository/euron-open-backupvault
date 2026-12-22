"""The worker: ``backupvault worker``.

One loop. Each pass, while there is capacity (``WORKER_CONCURRENCY`` items):

1. claim queued backup runs (``FOR UPDATE SKIP LOCKED``, highest priority first) and execute them;
2. claim planned-and-confirmed restores, and queued recovery tests;
3. schedule jobs that are due (an idempotency key per slot, so two workers never queue the
   same run twice);
4. sweeps: re-verify artifacts, repair missing copies from a healthy one, carry out deletions,
   deliver notifications, queue due recovery tests;
5. every 30 seconds, housekeeping: expire undelivered agent operations, mark silent servers
   offline, requeue runs whose worker died, fail restores and recovery tests whose worker died.

Between passes it blocks on the Redis wake-up list (core/queue.py), so new work starts at
once, and polls Postgres every ``WORKER_POLL_INTERVAL_S`` regardless. Stateless and safe to
run as several replicas. SIGTERM stops claiming and lets running work finish.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import signal
import socket
import uuid
from collections.abc import Coroutine
from datetime import UTC, datetime, timedelta
from typing import Any

from prometheus_client import start_http_server
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from backupvault import __version__
from backupvault.agents import service as agents
from backupvault.audit.service import SYSTEM
from backupvault.core import metrics, queue
from backupvault.core.config import Settings, get_settings
from backupvault.core.container import Container
from backupvault.core.db import import_all_models
from backupvault.core.logs import configure_logging
from backupvault.jobs.models import BackupJob
from backupvault.jobs.schedule import next_run
from backupvault.notifications import service as notifications
from backupvault.recovery import service as recovery
from backupvault.restores import service as restores
from backupvault.runs import maintenance
from backupvault.runs import service as runs
from backupvault.servers import repository as servers
from backupvault.system.models import WorkerHeartbeat

log = logging.getLogger("backupvault.worker")
SHUTDOWN_GRACE_S = 120.0
HOUSEKEEPING_S = 30.0


def worker_name() -> str:
    return f"{socket.gethostname()}:{os.getpid()}"


class Worker:
    def __init__(self, container: Container, settings: Settings, name: str | None = None) -> None:
        self.c = container
        self.settings = settings
        self.name = name or worker_name()
        self.started_at = datetime.now(UTC)
        self.stats: dict[str, Any] = {
            "loops": 0,
            "runs": 0,
            "restores": 0,
            "tests": 0,
            "scheduled": 0,
            "errors": 0,
        }
        self.work: set[asyncio.Task[Any]] = set()
        self._last_housekeeping = 0.0

    def _spawn(self, coro: Coroutine[Any, Any, Any], label: str) -> None:
        task = asyncio.create_task(coro, name=label)
        self.work.add(task)

        def done(t: asyncio.Task[Any]) -> None:
            self.work.discard(t)
            if not t.cancelled() and t.exception() is not None:
                self.stats["errors"] += 1
                log.error("work item failed", exc_info=t.exception(), extra={"item": label})

        task.add_done_callback(done)

    async def heartbeat(self) -> None:
        async with self.c.db.sessionmaker() as session:
            stmt = insert(WorkerHeartbeat).values(
                name=self.name,
                started_at=self.started_at,
                last_seen_at=datetime.now(UTC),
                version=__version__,
                stats=self.stats,
            )
            await session.execute(
                stmt.on_conflict_do_update(
                    index_elements=[WorkerHeartbeat.name],
                    set_={"last_seen_at": stmt.excluded.last_seen_at, "stats": stmt.excluded.stats},
                )
            )
            await session.commit()

    async def _run(self, run_id: uuid.UUID) -> None:
        await runs.execute(self.c, run_id)
        self.stats["runs"] += 1

    async def _restore(self, rid: uuid.UUID) -> None:
        await restores.execute(self.c, rid)
        self.stats["restores"] += 1

    async def _test(self, tid: uuid.UUID) -> None:
        await recovery.execute(self.c, tid)
        self.stats["tests"] += 1

    async def claim(self) -> int:
        claimed = 0
        while len(self.work) < self.settings.worker_concurrency:
            if (run_id := await runs.claim_next(self.c, self.name)) is not None:
                self._spawn(self._run(run_id), f"run:{run_id}")
            elif (rid := await restores.claim_next(self.c)) is not None:
                self._spawn(self._restore(rid), f"restore:{rid}")
            elif (tid := await recovery.claim_next(self.c)) is not None:
                self._spawn(self._test(tid), f"test:{tid}")
            else:
                break
            claimed += 1
        return claimed

    async def schedule(self) -> int:
        """Queue a run for every enabled job whose next time has come, and move it on."""
        now = datetime.now(UTC)
        made = 0
        async with self.c.db.sessionmaker() as session:
            due = list(
                await session.scalars(
                    select(BackupJob)
                    .where(
                        BackupJob.enabled.is_(True),
                        BackupJob.next_run_at.is_not(None),
                        BackupJob.next_run_at <= now,
                    )
                    .order_by(BackupJob.next_run_at)
                    .limit(50)
                    .with_for_update(skip_locked=True)
                )
            )
            for job in due:
                slot = job.next_run_at
                assert slot is not None
                run = await runs.request_run(
                    self.c,
                    session,
                    job,
                    trigger="schedule",
                    actor=SYSTEM,
                    idempotency_key=f"{job.id}:{slot.isoformat()}",
                )
                job.next_run_at = next_run(
                    job.schedule_kind,
                    job.schedule_every_s,
                    job.schedule_cron,
                    max(now, slot),
                    job.window_start,
                    job.window_end,
                )
                made += 1 if run else 0
            await session.commit()
        self.stats["scheduled"] += made
        return made

    async def sweeps(self) -> int:
        done = await maintenance.sweep_verification(self.c)
        done += await maintenance.sweep_repairs(self.c)
        done += await maintenance.sweep_deletions(self.c)
        done += await notifications.deliver_pending(self.c)
        return done

    async def housekeeping(self) -> None:
        loop_now = asyncio.get_running_loop().time()
        if loop_now - self._last_housekeeping < HOUSEKEEPING_S:
            return
        self._last_housekeeping = loop_now
        async with self.c.db.sessionmaker() as session:
            expired = await agents.expire_stale(session)
            offline = await servers.mark_offline(
                session, timedelta(seconds=self.settings.agent_offline_after_s)
            )
        lost = await runs.requeue_lost(self.c)
        lost_other = await restores.fail_lost(self.c) + await recovery.fail_lost(self.c)
        tests = await recovery.schedule_due(self.c)
        if expired or offline or lost or lost_other or tests:
            log.info(
                "housekeeping",
                extra={
                    "expired_jobs": expired,
                    "offline_servers": offline,
                    "requeued_runs": lost,
                    "failed_lost_restores_and_tests": lost_other,
                    "scheduled_tests": tests,
                },
            )

    async def tick(self) -> int:
        self.stats["loops"] += 1
        try:
            await self.heartbeat()
            claimed = await self.claim()
            claimed += await self.schedule()
            claimed += await self.sweeps()
            await self.housekeeping()
        except Exception:
            self.stats["errors"] += 1
            metrics.WORKER_TICKS.labels("error").inc()
            log.exception("worker loop failed")
            return 0
        metrics.WORKER_TICKS.labels("ok").inc()
        return claimed

    async def serve(self, stop: asyncio.Event) -> None:
        log.info("worker started", extra={"worker": self.name})
        while not stop.is_set():
            claimed = await self.tick()
            if claimed:
                continue
            waiter = asyncio.create_task(
                queue.wait(self.c.redis, queue.WORKER, self.settings.worker_poll_interval_s)
            )
            stopper = asyncio.create_task(stop.wait())
            await asyncio.wait({waiter, stopper}, return_when=asyncio.FIRST_COMPLETED)
            for t in (waiter, stopper):
                t.cancel()
        if self.work:
            log.info("waiting for running work", extra={"items": len(self.work)})
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(
                    asyncio.gather(*self.work, return_exceptions=True), timeout=SHUTDOWN_GRACE_S
                )
        log.info("worker stopped", extra={"worker": self.name})


async def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    import_all_models()
    if settings.worker_metrics_port:
        start_http_server(settings.worker_metrics_port)
    container = Container.build(settings)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    worker = Worker(container, settings)
    try:
        await worker.serve(stop)
    finally:
        await container.close()
