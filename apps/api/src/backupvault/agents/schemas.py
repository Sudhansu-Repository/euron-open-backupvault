"""The parameters of every agent operation, validated before an operation is queued.

The agent validates the same constraints again before it runs anything (defence in depth:
the agent trusts the signature, not the shape). Parameters are deliberately shallow here:
the control plane builds them from its own records, and the agent checks the details (a
destination's required fields, an engine's connection settings) where it uses them.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class OpParams(BaseModel):
    model_config = ConfigDict(extra="allow", frozen=False)


class NoParams(OpParams):
    model_config = ConfigDict(extra="forbid")


class DestCheck(OpParams):
    dest: dict[str, Any]


class DbCheck(OpParams):
    connection: dict[str, Any]


class Backup(OpParams):
    run_id: str = Field(max_length=64)
    name: str = Field(max_length=128)
    sealing: dict[str, Any]
    destinations: list[dict[str, Any]] = Field(min_length=1, max_length=16)


class Restore(OpParams):
    pass


class RecoveryTest(OpParams):
    kind: str = Field(pattern=r"^(database|files)$")


class ArtifactVerify(OpParams):
    artifact: dict[str, Any]


class ArtifactCopy(OpParams):
    source: dict[str, Any]
    target: dict[str, Any]


class ArtifactDelete(OpParams):
    dest: dict[str, Any]
    key: str = Field(min_length=1, max_length=512)


PARAMS: dict[str, type[OpParams]] = {
    "agent.info": NoParams,
    "dest.check": DestCheck,
    "db.check": DbCheck,
    "backup.database": Backup,
    "backup.files": Backup,
    "restore.database": Restore,
    "restore.files": Restore,
    "recovery.test": RecoveryTest,
    "artifact.verify": ArtifactVerify,
    "artifact.copy": ArtifactCopy,
    "artifact.delete": ArtifactDelete,
}
