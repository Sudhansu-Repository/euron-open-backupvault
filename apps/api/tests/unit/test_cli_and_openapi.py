"""The command line and the published API document."""

from pathlib import Path

import pytest

from backupvault import cli

ROOT = Path(__file__).resolve().parents[4]


def test_every_command_is_known() -> None:
    parser = cli.build_parser()
    for command in ("serve", "gateway", "worker", "migrate", "seed", "openapi"):
        assert parser.parse_args([command]).command == command
    assert parser.parse_args(["create-admin", "--email", "a@b.test"]).name == "Admin"
    with pytest.raises(SystemExit):
        parser.parse_args(["nonsense"])


def test_openapi_document_matches_the_committed_file(capsys: pytest.CaptureFixture[str]) -> None:
    cli.main(["openapi"])
    printed = capsys.readouterr().out
    committed = (ROOT / "docs" / "api" / "openapi.yaml").read_text()
    assert printed == committed, "run `make openapi` and commit docs/api/openapi.yaml"
