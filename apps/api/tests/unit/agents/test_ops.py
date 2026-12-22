"""The Python and Go allowlists of agent operations must be the same list."""

import re
from pathlib import Path

from backupvault.agents.models import OPS
from backupvault.agents.schemas import PARAMS

GO = Path(__file__).parents[4] / "agent" / "internal" / "ops" / "ops.go"


def test_python_and_go_allowlists_match() -> None:
    names = re.findall(r'Op\w+\s*=\s*"([a-z.]+)"', GO.read_text())
    assert sorted(names) == sorted(OPS)


def test_every_operation_has_a_parameter_model() -> None:
    assert set(PARAMS) == set(OPS)
