"""The Python side of the key handling, held to the same vector as the Go side
(apps/agent/internal/vault/vault_test.go TestInteropVector)."""

import pytest

from backupvault.keys import vaultfmt

VECTOR_KEY = b"\x11" * 32
VECTOR_ID = "aaaaaaaa-0000-0000-0000-000000000000"
VECTOR_TEXT = "BVRK1-aaaaaaaa-CEIRCE-IRCEIR-CEIRCE-IRCEIR-CEIRCE-IRCEIR-CEIRCE-IRCEIR-CEI3YS-JA3A"


def test_recovery_key_text_matches_the_go_vector() -> None:
    assert vaultfmt.format_recovery_key(VECTOR_KEY, VECTOR_ID) == VECTOR_TEXT
    assert vaultfmt.parse_recovery_key(VECTOR_TEXT) == VECTOR_KEY


def test_parse_forgives_case_and_whitespace() -> None:
    assert (
        vaultfmt.parse_recovery_key("  " + VECTOR_TEXT.lower().replace("-", " - ") + "\n")
        == VECTOR_KEY
    )


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "hello",
        "BVRK1-aaaaaaaa",
        VECTOR_TEXT[:-4],
        VECTOR_TEXT.replace("CEIRCE-IRCEIR", "CEIRCE-IRCEIQ", 1),
    ],
)
def test_parse_rejects_typos_and_garbage(bad: str) -> None:
    with pytest.raises(ValueError):
        vaultfmt.parse_recovery_key(bad)


def test_wrapped_key_round_trip_and_binding() -> None:
    kek, dek = vaultfmt.new_key(), vaultfmt.new_key()
    wrapped = vaultfmt.wrap_dek(kek, dek, "key-a")
    assert vaultfmt.unwrap_dek(kek, wrapped, "key-a") == dek
    with pytest.raises(vaultfmt.WrongKeyError):
        vaultfmt.unwrap_dek(kek, wrapped, "key-b")
    with pytest.raises(vaultfmt.WrongKeyError):
        vaultfmt.unwrap_dek(vaultfmt.new_key(), wrapped, "key-a")
    with pytest.raises(vaultfmt.WrongKeyError):
        vaultfmt.unwrap_dek(kek, b"short", "key-a")


def test_two_wraps_of_one_key_differ() -> None:
    kek, dek = vaultfmt.new_key(), vaultfmt.new_key()
    assert vaultfmt.wrap_dek(kek, dek, "k") != vaultfmt.wrap_dek(kek, dek, "k")
