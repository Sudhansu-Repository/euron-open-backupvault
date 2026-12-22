# Threat model

## Assets

Backup data, recovery and data keys, database and storage credentials, the signing key, the
integrity of restores, and the audit trail.

## Trust boundaries

Browser to web and API; agent to gateway; agent to databases and destinations; control plane to
PostgreSQL, Redis, KMS and object storage.

## Threats and mitigations

| Threat | Mitigation | What remains |
| --- | --- | --- |
| Destination is read by an attacker | client-side encryption; no key stored at the destination | header names, sizes and timing are visible |
| Destination modifies, truncates or reorders data | authenticated chunks, trailer, recorded SHA-256, scheduled verification | |
| Destination deletes data | several destinations, repair, alerts | the agent credentials can delete too: there is no built-in immutability |
| Control-plane database is stolen | secrets sealed; keys useless without the master key or KMS | metadata (names, table counts, file paths) is readable |
| Control plane is compromised | none that fully holds | it can unseal keys and credentials, and direct agents to read and overwrite files as root |
| Someone on the network impersonates the control plane | operations are signed with a pinned key; TLS | the key is pinned from the first enrollment response |
| Stolen enrollment link | one-time, short-lived, rate limited | whoever uses it first gets that server's identity |
| Stolen agent secret | scoped to one server; re-enroll revokes it | it can receive that server's operations, including data keys |
| Operator abuses restore | roles, preview, typed confirmation, audit | operators can write files as root and add database sources: treat them as trusted |
| Audit tampering | database trigger refuses update and delete | a database superuser can remove the trigger |
| Password guessing | rate limit, lockout, Argon2 | lockout can be used to annoy a known account |
| SSRF through notifications | address checks | a DNS answer could change between check and send |
| Metrics disclosure | bearer `METRICS_TOKEN` on the API and gateway (required in production), 404 at the load balancer on the dashboard hostname | anyone holding the token can read operational counters |
| Lost recovery key and control plane | export and custody drill | unrecoverable by design |

## Out of scope

A compromised protected server (it has the data already), a compromised cloud account, and
denial of service by resource exhaustion.
