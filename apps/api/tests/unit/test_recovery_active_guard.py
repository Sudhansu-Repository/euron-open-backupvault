"""One recovery test per job at a time (acceptance 8: no duplicate work)."""

import uuid
from types import SimpleNamespace
from typing import Any

import pytest

from backupvault.core.errors import ConflictError
from backupvault.recovery import service


class _Session:
    """Only answers the 'is a test already active' query."""

    def __init__(self, active: uuid.UUID | None) -> None:
        self.active = active

    async def scalar(self, _statement: Any) -> uuid.UUID | None:
        return self.active


async def test_a_second_test_is_refused_while_one_is_active() -> None:
    job: Any = SimpleNamespace(id=uuid.uuid4(), org_id=uuid.uuid4())
    with pytest.raises(ConflictError) as raised:
        await service.request_test(
            None,  # type: ignore[arg-type]
            _Session(uuid.uuid4()),  # type: ignore[arg-type]
            job,
            trigger="manual",
            run_id=None,
            requested_by=None,
        )
    assert raised.value.code == "test_active"
