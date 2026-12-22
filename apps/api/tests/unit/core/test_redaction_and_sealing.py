import asyncio

import pytest

from backupvault.core.sealing import LocalSealer
from backupvault.logs.redaction import Redactor


def test_secret_values_and_shapes_are_redacted() -> None:
    r = Redactor({"DB": "hunter2-hunter2"})
    out, n = r.redact(
        "connect hunter2-hunter2 key BVRK1-AAAAAAAA-CEIRCE-IRCEIR-CEIRCE-IRCEIR and https://u:p@h/x"
    )
    assert "hunter2" not in out and "BVRK1-AAAAAAAA" not in out and "u:p@" not in out
    assert n >= 3


def test_a_sealed_value_is_bound_to_its_record() -> None:
    sealer = LocalSealer("m" * 40)

    async def go() -> None:
        sealed = await sealer.seal("secret", "db_connection:1")
        assert b"secret" not in sealed
        assert await sealer.open(sealed, "db_connection:1") == "secret"
        with pytest.raises(Exception):
            await sealer.open(sealed, "db_connection:2")

    asyncio.run(go())


class _FakeKms:
    """Stands in for AWS KMS, including its 4096 byte plaintext limit."""

    def encrypt(
        self, KeyId: str, Plaintext: bytes, EncryptionContext: dict[str, str]
    ) -> dict[str, bytes]:
        if len(Plaintext) > 4096:
            raise ValueError("Member must have length less than or equal to 4096")
        tag = repr(sorted(EncryptionContext.items())).encode()
        return {"CiphertextBlob": b"wrapped:" + tag + b"|" + Plaintext[::-1]}

    def decrypt(self, CiphertextBlob: bytes, EncryptionContext: dict[str, str]) -> dict[str, bytes]:
        tag, _, body = CiphertextBlob[len(b"wrapped:") :].partition(b"|")
        if tag != repr(sorted(EncryptionContext.items())).encode():
            raise ValueError("encryption context mismatch")
        return {"Plaintext": body[::-1]}


async def test_kms_sealer_handles_values_larger_than_the_kms_limit() -> None:
    from backupvault.core.sealing import KmsSealer

    sealer = KmsSealer(_FakeKms(), "alias/test")
    big = "x" * 200_000
    sealed = await sealer.seal(big, "agent_job:1")
    assert big.encode() not in sealed
    assert await sealer.open(sealed, "agent_job:1") == big


async def test_kms_sealed_value_does_not_open_for_another_record() -> None:
    import pytest

    from backupvault.core.sealing import KmsSealer

    sealer = KmsSealer(_FakeKms(), "alias/test")
    sealed = await sealer.seal("secret", "agent_job:1")
    with pytest.raises(ValueError):
        await sealer.open(sealed, "agent_job:2")
