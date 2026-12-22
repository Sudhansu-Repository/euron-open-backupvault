from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import Field, model_validator

from backupvault.core.schemas import ApiModel
from backupvault.resources.schemas import NAME, clean_path

Kind = Literal["local", "s3", "sftp"]
SECRET_FIELDS = {
    "local": (),
    "s3": ("access_key_id", "secret_access_key", "session_token"),
    "sftp": ("password", "private_key"),
}
CONFIG_FIELDS = {
    "local": ("path", "shared"),
    "s3": ("bucket", "endpoint", "region", "prefix", "path_style", "create_bucket"),
    "sftp": ("host", "port", "username", "path", "host_key"),
}


def normalize(kind: str, config: dict[str, Any], secrets: dict[str, str]) -> dict[str, Any]:
    """Keep only the known fields of a destination kind and check the required ones."""
    cfg = {k: v for k, v in config.items() if k in CONFIG_FIELDS[kind] and v not in (None, "")}
    if kind == "local":
        cfg["path"] = clean_path(str(cfg.get("path", "")))
        cfg["shared"] = bool(cfg.get("shared", False))
    elif kind == "s3":
        if not cfg.get("bucket"):
            raise ValueError("an S3 destination needs a bucket")
        cfg.setdefault("region", "us-east-1")
        if cfg.get("endpoint") and not str(cfg["endpoint"]).startswith(("http://", "https://")):
            raise ValueError("the endpoint must start with http:// or https://")
        if cfg.get("prefix"):
            cfg["prefix"] = str(cfg["prefix"]).strip("/")
    else:
        if not (cfg.get("host") and cfg.get("username")):
            raise ValueError("an SFTP destination needs a host and a username")
        cfg["port"] = int(cfg.get("port", 22))
        cfg["path"] = clean_path(str(cfg.get("path", "/backups")))
    return cfg


class DestinationCreate(ApiModel):
    org_id: uuid.UUID
    name: str = Field(min_length=1, max_length=64, pattern=NAME)
    kind: Kind
    config: dict[str, Any] = Field(default_factory=dict)
    secrets: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check(self) -> DestinationCreate:
        self.config = normalize(self.kind, self.config, self.secrets)
        allowed = SECRET_FIELDS[self.kind]
        self.secrets = {k: v for k, v in self.secrets.items() if k in allowed and v}
        if self.kind == "s3" and not (
            self.secrets.get("access_key_id") and self.secrets.get("secret_access_key")
        ):
            raise ValueError("an S3 destination needs an access key and a secret key")
        if self.kind == "sftp" and not (
            self.secrets.get("password") or self.secrets.get("private_key")
        ):
            raise ValueError("an SFTP destination needs a password or a private key")
        return self


class DestinationUpdate(ApiModel):
    name: str | None = Field(None, min_length=1, max_length=64, pattern=NAME)
    config: dict[str, Any] | None = None
    secrets: dict[str, str] | None = Field(
        None, description="Only the secrets you send are replaced; they are never returned"
    )


class DestinationOut(ApiModel):
    id: uuid.UUID
    org_id: uuid.UUID
    name: str
    kind: Kind
    config: dict[str, Any]
    secrets_set: list[str]
    status: Literal["unknown", "ok", "error"]
    status_detail: str
    latency_ms: int | None
    free_bytes: int | None
    checked_at: datetime | None
    used_bytes: int
    artifacts: int
    jobs: int
    created_at: datetime
