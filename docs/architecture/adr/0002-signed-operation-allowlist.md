# ADR 0002: a fixed, signed list of operations

Status: accepted.

**Decision.** The agent accepts only 11 named operations, signed with Ed25519, addressed to its
server, unexpired and not seen before. There is no run-a-command operation.

**Consequences.** Injecting work needs the signing key. New behaviour needs a new agent release.
A compromised control plane can still misuse the allowed operations.
