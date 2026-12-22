"""Sealing of secrets before they are stored: database passwords, destination credentials,
recovery and data keys, notification targets and the agent signing key (envelope encryption).

``local`` uses AES-256-GCM with a key derived from LOCAL_MASTER_KEY. ``kms`` calls AWS KMS
(Floci locally) with an encryption context bound to the record, so a sealed value copied to
another record fails to open. Either way the plaintext exists only in the moment it
is used (an SSH session, a clone, an agent job), and is never returned by the API.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
from typing import Any, Protocol

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_LOCAL_VERSION = b"\x01"
_KMS_VERSION = b"\x02"


class KeySealer(Protocol):
    async def seal(self, plaintext: str, context: str) -> bytes: ...
    async def open(self, sealed: bytes, context: str) -> str: ...


class LocalSealer:
    def __init__(self, master_key: str) -> None:
        self._aes = AESGCM(hashlib.sha256(master_key.encode()).digest())

    async def seal(self, plaintext: str, context: str) -> bytes:
        nonce = os.urandom(12)
        return (
            _LOCAL_VERSION + nonce + self._aes.encrypt(nonce, plaintext.encode(), context.encode())
        )

    async def open(self, sealed: bytes, context: str) -> str:
        if sealed[:1] != _LOCAL_VERSION:
            raise ValueError("unknown sealed format")
        nonce, ciphertext = sealed[1:13], sealed[13:]
        return self._aes.decrypt(nonce, ciphertext, context.encode()).decode()


class KmsSealer:
    """Envelope encryption: a fresh data key encrypts the value, KMS wraps only that key.

    KMS Encrypt accepts at most 4096 bytes, and an agent job can carry far more (the file
    index of a large directory), so the value itself never goes to KMS.
    """

    def __init__(self, kms_client: Any, key_id: str) -> None:
        self._kms = kms_client
        self._key_id = key_id

    def _ctx(self, context: str) -> dict[str, str]:
        return {"backupvault:record": context}

    async def seal(self, plaintext: str, context: str) -> bytes:
        data_key = os.urandom(32)
        resp = await asyncio.to_thread(
            self._kms.encrypt,
            KeyId=self._key_id,
            Plaintext=data_key,
            EncryptionContext=self._ctx(context),
        )
        wrapped = bytes(resp["CiphertextBlob"])
        nonce = os.urandom(12)
        body = AESGCM(data_key).encrypt(nonce, plaintext.encode(), context.encode())
        return _KMS_VERSION + len(wrapped).to_bytes(2, "big") + wrapped + nonce + body

    async def open(self, sealed: bytes, context: str) -> str:
        if sealed[:1] != _KMS_VERSION:
            raise ValueError("unknown sealed format")
        n = int.from_bytes(sealed[1:3], "big")
        wrapped, rest = sealed[3 : 3 + n], sealed[3 + n :]
        resp = await asyncio.to_thread(
            self._kms.decrypt,
            CiphertextBlob=wrapped,
            EncryptionContext=self._ctx(context),
        )
        data_key = bytes(resp["Plaintext"])
        return AESGCM(data_key).decrypt(rest[:12], rest[12:], context.encode()).decode()
