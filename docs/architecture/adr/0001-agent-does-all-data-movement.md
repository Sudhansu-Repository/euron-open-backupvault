# ADR 0001: agents move data, the control plane does not

Status: accepted.

**Context.** Pulling database dumps through a central service needs inbound access to servers and
puts plaintext there.

**Decision.** A Go agent on each server dumps, compresses, encrypts and uploads, and connects
outbound only.

**Consequences.** No inbound ports on servers and no plaintext in the control plane. The agent
needs client tools and root, and a destination must be reachable from the server.
