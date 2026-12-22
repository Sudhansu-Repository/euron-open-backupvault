from __future__ import annotations

import posixpath
import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator, model_validator

from backupvault.core.schemas import ApiModel

Engine = Literal["postgresql", "mysql", "mariadb", "sqlite"]
NAME = r"^[A-Za-z0-9][A-Za-z0-9 ._-]*$"
DEFAULT_PORTS = {"postgresql": 5432, "mysql": 3306, "mariadb": 3306}


def clean_path(p: str) -> str:
    p = p.strip()
    if not p.startswith("/") or "\x00" in p or ".." in p.split("/"):
        raise ValueError(f"{p!r}: use an absolute path without ..")
    return posixpath.normpath(p)


class ConnectionCreate(ApiModel):
    org_id: uuid.UUID
    server_id: uuid.UUID
    name: str = Field(min_length=1, max_length=64, pattern=NAME)
    engine: Engine
    host: str = Field("", max_length=253)
    port: int = Field(0, ge=0, le=65535)
    database: str = Field("", max_length=128)
    username: str = Field("", max_length=128)
    password: str = Field("", max_length=1024)
    path: str = Field("", max_length=1024, description="SQLite: the database file on the server")
    tls: bool = False

    @model_validator(mode="after")
    def _by_engine(self) -> ConnectionCreate:
        if self.engine == "sqlite":
            if not self.path:
                raise ValueError("a SQLite connection needs the path of the database file")
            self.path = clean_path(self.path)
        else:
            if not (self.host and self.database and self.username):
                raise ValueError("host, database and username are required")
            self.port = self.port or DEFAULT_PORTS[self.engine]
        return self


class ConnectionUpdate(ApiModel):
    name: str | None = Field(None, min_length=1, max_length=64, pattern=NAME)
    host: str | None = Field(None, max_length=253)
    port: int | None = Field(None, ge=1, le=65535)
    database: str | None = Field(None, max_length=128)
    username: str | None = Field(None, max_length=128)
    password: str | None = Field(
        None, max_length=1024, description="Set to change it; never returned"
    )
    path: str | None = Field(None, max_length=1024)
    tls: bool | None = None

    @field_validator("path")
    @classmethod
    def _path(cls, v: str | None) -> str | None:
        return clean_path(v) if v else v


class ConnectionOut(ApiModel):
    id: uuid.UUID
    org_id: uuid.UUID
    server_id: uuid.UUID
    server_name: str
    name: str
    engine: Engine
    host: str
    port: int
    database: str
    username: str
    path: str
    tls: bool
    has_password: bool
    status: Literal["unknown", "ok", "error"]
    status_detail: str
    server_version: str | None
    size_bytes: int | None
    table_count: int | None
    checked_at: datetime | None
    jobs: int
    created_at: datetime


class SourceCreate(ApiModel):
    org_id: uuid.UUID
    server_id: uuid.UUID
    name: str = Field(min_length=1, max_length=64, pattern=NAME)
    paths: list[str] = Field(min_length=1, max_length=50)
    include: list[str] = Field(default_factory=list, max_length=100)
    exclude: list[str] = Field(default_factory=list, max_length=100)
    follow_symlinks: bool = False

    @field_validator("paths")
    @classmethod
    def _paths(cls, v: list[str]) -> list[str]:
        return [clean_path(p) for p in v]


class SourceUpdate(ApiModel):
    name: str | None = Field(None, min_length=1, max_length=64, pattern=NAME)
    paths: list[str] | None = Field(None, min_length=1, max_length=50)
    include: list[str] | None = Field(None, max_length=100)
    exclude: list[str] | None = Field(None, max_length=100)
    follow_symlinks: bool | None = None

    @field_validator("paths")
    @classmethod
    def _paths(cls, v: list[str] | None) -> list[str] | None:
        return [clean_path(p) for p in v] if v else v


class SourceOut(ApiModel):
    id: uuid.UUID
    org_id: uuid.UUID
    server_id: uuid.UUID
    server_name: str
    name: str
    paths: list[str]
    include: list[str]
    exclude: list[str]
    follow_symlinks: bool
    jobs: int
    created_at: datetime
