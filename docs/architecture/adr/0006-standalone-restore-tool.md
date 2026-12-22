# ADR 0006: a restore tool that needs no control plane

Status: accepted.

**Decision.** Ship `backupvault-restore`, which needs only the artifact and the recovery key.

**Consequences.** The artifact format is a public contract: a change needs a new version and
continued support for reading the old one.
