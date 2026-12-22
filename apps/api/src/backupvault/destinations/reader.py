"""Read-only access to a destination from the control plane, used only to stream an
encrypted archive to a browser. Everything else (writing, verifying, deleting) goes through
an agent. The bytes streamed are ciphertext: the control plane does not decrypt them."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import asyncssh
import boto3
from botocore.config import Config

from backupvault.core.errors import UnprocessableError
from backupvault.destinations.models import Destination

CHUNK = 1 << 20


def _join(prefix: str, key: str) -> str:
    return f"{prefix.strip('/')}/{key}" if prefix else key


def ensure_streamable(d: Destination) -> None:
    """Refuse before any bytes are sent: an error raised mid-stream cannot become a 4xx."""
    if d.kind == "local" and not d.config.get("shared"):
        raise UnprocessableError(
            "This destination is a path on a server, not visible to the control plane. "
            "Mark it shared if the control plane mounts the same path, or restore from it "
            "with the standalone tool on that server.",
            code="download_unavailable",
        )


async def stream(d: Destination, secrets: dict[str, str], key: str) -> AsyncIterator[bytes]:
    ensure_streamable(d)
    if d.kind == "local":
        root = await asyncio.to_thread(Path(d.config["path"]).resolve)
        path = await asyncio.to_thread((root / key).resolve)
        if not path.is_relative_to(root):
            raise UnprocessableError("Invalid object key", code="bad_key")
        f = await asyncio.to_thread(path.open, "rb")
        try:
            while chunk := await asyncio.to_thread(f.read, CHUNK):
                yield chunk
        finally:
            f.close()
    elif d.kind == "s3":
        cfg: dict[str, Any] = d.config
        client = boto3.client(
            "s3",
            endpoint_url=cfg.get("endpoint") or None,
            region_name=cfg.get("region", "us-east-1"),
            aws_access_key_id=secrets.get("access_key_id"),
            aws_secret_access_key=secrets.get("secret_access_key"),
            aws_session_token=secrets.get("session_token") or None,
            config=Config(
                s3={
                    "addressing_style": "path"
                    if cfg.get("path_style", True) or cfg.get("endpoint")
                    else "auto"
                }
            ),
        )
        resp = await asyncio.to_thread(
            client.get_object, Bucket=cfg["bucket"], Key=_join(cfg.get("prefix", ""), key)
        )
        body = resp["Body"]
        try:
            while chunk := await asyncio.to_thread(body.read, CHUNK):
                yield chunk
        finally:
            body.close()
    else:
        cfg = d.config
        pinned = cfg.get("host_key")
        if not pinned:
            raise UnprocessableError(
                "The SFTP host key is not pinned yet: test the destination first",
                code="host_key_unpinned",
            )

        class _Client(asyncssh.SSHClient):
            def validate_host_public_key(
                self, host: str, addr: str, port: int, key: asyncssh.SSHKey
            ) -> bool:
                return bool(key.get_fingerprint("sha256") == pinned)

        client_keys = (
            [asyncssh.import_private_key(secrets["private_key"])]
            if secrets.get("private_key")
            else None
        )
        conn = await asyncssh.connect(
            cfg["host"],
            int(cfg.get("port", 22)),
            username=cfg["username"],
            password=secrets.get("password") or None,
            client_keys=client_keys,
            client_factory=_Client,
            known_hosts=None,
        )
        try:
            async with conn.start_sftp_client() as sftp:
                remote = f"{cfg.get('path', '/').rstrip('/')}/{key}"
                async with sftp.open(remote, "rb") as handle:
                    while block := await handle.read(CHUNK):
                        yield block if isinstance(block, bytes) else block.encode()
        finally:
            conn.close()
