# Security

## Authentication and authorization

- Passwords: Argon2; at least 10 characters with upper case, lower case and a digit.
- Sessions: HS256 JWT signed with `SESSION_SECRET`, `SESSION_TTL_HOURS` (12). Sent as a bearer
  token or the HttpOnly, SameSite=Lax `bv_session` cookie. Cookie-authenticated changes need
  `X-BV-CSRF: 1`. Sign-out revokes the token; a password change ends every session.
- Sign-in: `LOGIN_RPM_PER_IP` (20) per address, and 15 minutes lockout after 5 failures.
- There is no self-registration, SSO or MFA.

| Role | Can |
| --- | --- |
| viewer | read everything that is not a secret |
| operator | viewer, plus connections, file sources, jobs, runs, verify, restore, recovery tests, delete and protect backups, download |
| admin | operator, plus servers, destinations, keys, policies, notification channels, members, audit log |

An instance administrator is admin of every organization.

## Secrets

Database passwords, destination credentials, recovery keys, webhook URLs, the signing key and the
secret part of agent operations are sealed with AES-256-GCM, bound to their record. In `local`
mode the key derives from `LOCAL_MASTER_KEY`; in `kms` mode each value has a data key wrapped by
KMS with the encryption context `backupvault:record`. Agent tokens are stored as hashes.

Run logs are redacted for known secret values and BackupVault credential shapes. Matching is
literal: a transformed secret is not caught.

## Transport and headers

The services speak HTTP; terminate TLS in front of them. The web app sets a Content Security
Policy and frame, type and referrer headers (HSTS in production). The API sets similar headers.

## Network guards

Webhook, Slack and Discord URLs must be HTTPS and must not resolve to private, loopback,
link-local or metadata addresses unless `NOTIFY_ALLOW_PRIVATE=true`; redirects are not followed.
Database hosts and storage endpoints are not filtered: they are expected to be internal.

## Containers

The control-plane image runs as uid 10001; Compose and ECS use a read-only root filesystem.
The agent runs as root on your server.

## Operator checklist

- Set `ENVIRONMENT=production` so unsafe settings stop the boot.
- Serve dashboard and gateway over HTTPS only. `/metrics` on both demands the bearer `METRICS_TOKEN`, which the production guard requires.
- Give admin and operator only to people you would give root on the protected servers.
- Export and prove every recovery key; store it away from the control plane.
- Use at least one destination on separate infrastructure, with credentials limited to it, and
  enable versioning or object lock there if the provider offers it.
- Test each SFTP destination once and check the pinned host key fingerprint.
- Back up the control plane's database and keep its sealing key.

See also the [threat model](threat-model.md).
