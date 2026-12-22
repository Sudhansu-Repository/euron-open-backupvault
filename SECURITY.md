# Security Policy

BackupVault handles database credentials, storage credentials, encryption keys and your backups,
and its agent runs as root on the servers it protects. We take reports seriously.

## Supported versions

| Version | Supported |
| --- | --- |
| 0.1.x | Yes |

## Reporting a vulnerability

**Please do not open a public issue for security problems.** Report privately through GitHub's
private vulnerability reporting on this repository ("Security" tab, "Report a vulnerability").

Include the affected component and version or commit, the impact, steps to reproduce and any
suggested fix.

| Stage | Target |
| --- | --- |
| Acknowledgement | within 3 business days |
| Initial assessment | within 7 business days |
| Fix or mitigation for critical and high issues | within 30 days |
| Disclosure | after a fix is released, with credit unless you prefer otherwise |

## Scope

In scope: this repository and the infrastructure it provisions with default settings, especially:

- making an agent run anything outside its operation list, or accept an unsigned, expired,
  replayed or misaddressed operation,
- turning an operator or admin input into command execution on a server,
- reading a sealed value or recovery key without the right role,
- reading or changing a backup without detection,
- losing a protected or last verified backup through retention,
- crossing organizations or roles,
- secrets in logs, and authentication bypass.

Out of scope: the local demo stack and its published demo passwords; the documented powers of
operator and admin roles; findings that need a compromised host or cloud account; resource
exhaustion of your own deployment.

The design and its limits: [security](docs/architecture/security.md),
[threat model](docs/architecture/threat-model.md).
