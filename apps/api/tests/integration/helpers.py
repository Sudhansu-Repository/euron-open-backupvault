"""Small helpers the integration tests share: commands on the test host, and polling."""

from __future__ import annotations

import asyncio
import os
import subprocess
import time
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

HOST = os.environ.get("TEST_HOST_CONTAINER", "backupvault-host-test-1")
PG_SOURCE = {"host": "pg-source", "user": "northwind", "password": "northwind-demo"}
PG_TARGET = {"host": "pg-target", "user": "restore", "password": "restore-demo"}
MYSQL_SOURCE = {"host": "mysql-source", "user": "root", "password": "root-demo"}
MYSQL_TARGET = {"host": "mysql-target", "user": "root", "password": "restore-demo"}


def uniq(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


def sh(script: str, *, check: bool = True, timeout: int = 120) -> str:
    """Run a shell script on the test host (the machine the agent runs on)."""
    done = subprocess.run(
        ["docker", "exec", HOST, "sh", "-c", script],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if check and done.returncode != 0:
        raise AssertionError(f"`{script}` failed ({done.returncode}): {done.stderr or done.stdout}")
    return done.stdout.strip()


def pg(server: dict[str, str], database: str, sql: str, *, check: bool = True) -> str:
    return sh(
        f"PGPASSWORD={server['password']} psql -h {server['host']} -U {server['user']} "
        f'-d {database} -X -At -v ON_ERROR_STOP=1 -c "{sql}"',
        check=check,
    )


def my(server: dict[str, str], database: str, sql: str) -> str:
    return sh(
        f"MYSQL_PWD={server['password']} mysql -h {server['host']} -u {server['user']} "
        f'--skip-ssl -N -B {database} -e "{sql}"'
    )


async def until(
    check: Callable[[], Awaitable[Any]], what: str, timeout_s: float = 120, every_s: float = 0.5
) -> Any:
    deadline = time.monotonic() + timeout_s
    last: Any = None
    while time.monotonic() < deadline:
        last = await check()
        if last:
            return last
        await asyncio.sleep(every_s)
    raise AssertionError(f"timed out after {timeout_s}s waiting for {what} (last: {last!r})")


def host_write(path: str, data: bytes) -> None:
    """Put bytes on the test host (stdin of a docker exec; no temp file on this machine)."""
    done = subprocess.run(
        ["docker", "exec", "-i", HOST, "sh", "-c", f"cat > {path}"],
        input=data,
        capture_output=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stderr.decode()


def host_exec_bytes(script: str, data: bytes, env: dict[str, str] | None = None) -> tuple[int, str]:
    flags = [x for k, v in (env or {}).items() for x in ("-e", f"{k}={v}")]
    done = subprocess.run(
        ["docker", "exec", "-i", *flags, HOST, "sh", "-c", script],
        input=data,
        capture_output=True,
        timeout=120,
        check=False,
    )
    return done.returncode, (done.stdout + done.stderr).decode(errors="replace")
