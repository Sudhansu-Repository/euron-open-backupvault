# ADR 0005: readiness comes from evidence, and untested is capped

Status: accepted.

**Decision.** The score is computed from backups, verification, copies, key custody, restore path
and recovery tests. Without a passing test it cannot exceed 69 or read `recoverable`.

**Consequences.** New jobs look incomplete until tested, on purpose.
