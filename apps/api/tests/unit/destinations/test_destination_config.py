import uuid

import pytest
from pydantic import ValidationError

from backupvault.destinations.schemas import DestinationCreate, normalize
from backupvault.recovery.service import image_for
from backupvault.resources.schemas import ConnectionCreate, clean_path
from backupvault.restores.schemas import RestorePlanIn, RestoreTarget

ORG = uuid.uuid4()


def test_unknown_config_fields_are_dropped_and_required_ones_checked() -> None:
    assert normalize("s3", {"bucket": "b", "evil": "x"}, {}) == {
        "bucket": "b",
        "region": "us-east-1",
    }
    with pytest.raises(ValueError):
        normalize("s3", {}, {})
    with pytest.raises(ValueError):
        normalize("sftp", {"host": "h"}, {})
    assert normalize("sftp", {"host": "h", "username": "u"}, {})["path"] == "/backups"


def test_destination_secrets_are_required_and_filtered() -> None:
    d = DestinationCreate(
        org_id=ORG,
        name="s",
        kind="s3",
        config={"bucket": "b"},
        secrets={"access_key_id": "a", "secret_access_key": "s", "junk": "x"},
    )
    assert set(d.secrets) == {"access_key_id", "secret_access_key"}
    with pytest.raises(ValidationError):
        DestinationCreate(org_id=ORG, name="s", kind="s3", config={"bucket": "b"}, secrets={})
    with pytest.raises(ValidationError):
        DestinationCreate(
            org_id=ORG, name="s", kind="sftp", config={"host": "h", "username": "u"}, secrets={}
        )
    with pytest.raises(ValidationError):
        DestinationCreate(org_id=ORG, name="l", kind="local", config={"path": "relative"})


def test_paths_must_be_absolute_and_clean() -> None:
    assert clean_path("/srv//app/") == "/srv/app"
    for bad in ("srv/app", "/srv/../etc", "/a\x00b"):
        with pytest.raises(ValueError):
            clean_path(bad)


def test_connection_rules_by_engine() -> None:
    base = {"org_id": ORG, "server_id": uuid.uuid4(), "name": "c"}
    assert (
        ConnectionCreate(**base, engine="postgresql", host="h", database="d", username="u").port
        == 5432
    )
    assert (
        ConnectionCreate(**base, engine="mysql", host="h", database="d", username="u").port == 3306
    )
    assert ConnectionCreate(**base, engine="sqlite", path="/srv/a.db").path == "/srv/a.db"
    with pytest.raises(ValidationError):
        ConnectionCreate(**base, engine="postgresql")
    with pytest.raises(ValidationError):
        ConnectionCreate(**base, engine="sqlite")


def test_a_restore_plan_needs_a_backup_or_a_time() -> None:
    target = RestoreTarget(path="/restore")
    with pytest.raises(ValidationError):
        RestorePlanIn(org_id=ORG, target=target)
    RestorePlanIn(org_id=ORG, run_id=uuid.uuid4(), target=target)


def test_the_recovery_test_image_matches_the_source_version() -> None:
    assert image_for("postgresql", "16.10") == "postgres:16.10-alpine"
    assert image_for("postgresql", "17.2") == "postgres:17.2-alpine"
    assert image_for("mysql", "8.4.6") == "mysql:8.4.6"
    assert image_for("mariadb", "11.4.5-MariaDB-ubu2404") == "mariadb:11.4.5"
    assert image_for("sqlite", "3.45.1") is None
    assert image_for("postgresql", "") is None
