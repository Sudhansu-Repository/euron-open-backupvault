"""The Python side of the artifact format's key handling. The Go agent and the standalone
``backupvault-restore`` tool implement the same wrap format and the same recovery key text
(apps/agent/internal/vault/keys.go); tests/unit/keys/test_vaultfmt.py holds a vector both
sides check."""

from __future__ import annotations

import base64
import os
import struct
import zlib

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

KEY_SIZE = 32
_WRAP_VERSION = 1
_PREFIX = "BVRK1"


class WrongKeyError(ValueError):
    """The key does not open this wrapped data key."""


def new_key() -> bytes:
    return os.urandom(KEY_SIZE)


def _aad(key_id: str) -> bytes:
    return f"bvault:dek:{key_id}".encode()


def wrap_dek(kek: bytes, dek: bytes, key_id: str) -> bytes:
    nonce = os.urandom(12)
    return bytes([_WRAP_VERSION]) + nonce + AESGCM(kek).encrypt(nonce, dek, _aad(key_id))


def unwrap_dek(kek: bytes, wrapped: bytes, key_id: str) -> bytes:
    if len(wrapped) < 1 + 12 + 16 or wrapped[0] != _WRAP_VERSION:
        raise WrongKeyError("malformed wrapped key")
    try:
        return AESGCM(kek).decrypt(wrapped[1:13], wrapped[13:], _aad(key_id))
    except InvalidTag as exc:
        raise WrongKeyError("wrong recovery key for this artifact") from exc


def format_recovery_key(kek: bytes, key_id: str) -> str:
    raw = kek + struct.pack(">I", zlib.crc32(kek) & 0xFFFFFFFF)
    enc = base64.b32encode(raw).decode().rstrip("=")
    groups = [enc[i : i + 6] for i in range(0, len(enc), 6)]
    return f"{_PREFIX}-{key_id.replace('-', '')[:8]}-" + "-".join(groups)


def parse_recovery_key(text: str) -> bytes:
    t = "".join(text.split()).upper()
    parts = t.split("-")
    if len(parts) < 3 or parts[0] != _PREFIX:
        raise ValueError("not a BackupVault recovery key (it should start with BVRK1-)")
    body = "".join(parts[2:])
    try:
        raw = base64.b32decode(body + "=" * (-len(body) % 8))
    except ValueError as exc:
        raise ValueError("the recovery key is incomplete or has a typo") from exc
    if len(raw) != KEY_SIZE + 4:
        raise ValueError("the recovery key is incomplete or has a typo")
    kek, want = raw[:KEY_SIZE], raw[KEY_SIZE:]
    if struct.unpack(">I", want)[0] != zlib.crc32(kek) & 0xFFFFFFFF:
        raise ValueError("the recovery key checksum does not match: check for a typo")
    return kek
