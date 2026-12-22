# ADR 0003: one data key per run, wrapped by a recovery key

Status: accepted.

**Decision.** Each run gets a random data key, stored in the artifact header wrapped by a
key-encryption key that the administrator can export.

**Consequences.** An artifact plus the recovery key is enough to restore. Rotating a key does not
re-encrypt old artifacts, so retired versions must be kept. The control plane can unwrap, so this
is not zero-knowledge encryption.
