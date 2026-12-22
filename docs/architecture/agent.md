# The server agent

## Enrollment

1. An admin adds a server. The API returns `curl -fsSL "<gateway>/agent/v1/install.sh?token=bve_..." | sudo sh`.
2. The script downloads the agent for `x86_64` or `aarch64`, writes
   `/etc/backupvault/agent.json` (mode 0600) and installs the `backupvault-agent` systemd unit,
   running as root. With `BACKUPVAULT_NO_SERVICE=1`, or without `systemctl`, it stops after
   writing the files.
3. The agent exchanges the one-time token (30 minutes by default) for an agent id and a `bva_`
   secret, and pins the control plane's Ed25519 public key in
   `/var/lib/backupvault/credentials.json`.

Creating a new install command revokes the old credential.

## Protocol

| Endpoint | Purpose |
| --- | --- |
| `GET /agent/v1/install.sh?token=` | installer script |
| `GET /agent/v1/download/linux-amd64` or `linux-arm64` | binary |
| `POST /agent/v1/enroll` | exchange the token |
| `POST /agent/v1/heartbeat` | every 15 s |
| `GET /agent/v1/jobs/next` | long poll, up to 25 s |
| `POST /agent/v1/jobs/{id}/result` | outcome |

Each operation is an envelope of `base64(JSON)` and its Ed25519 signature. The agent refuses a
bad signature, another server's id, an expired operation and a repeat. The repeat memory is held
in process for 24 hours.

## What the agent needs on the host

| For | Tool |
| --- | --- |
| PostgreSQL | `pg_dump`, `pg_restore`, `psql`; the client must be at least as new as the server |
| MySQL, MariaDB | `mysqldump`, `mysql` |
| SQLite | `sqlite3` |
| Recovery tests of server databases | Docker at `/var/run/docker.sock` (see below) |

It also needs free temporary space for PostgreSQL restores (the dump is spooled to disk) and
SQLite snapshots, outbound access to the gateway and to each destination, and network access to
the databases.

## Where a recovery test database runs

A database recovery test starts a throwaway container labelled `backupvault.managed` and removes
it afterwards. Where the agent finds it depends on one agent setting, `recovery_network`:

- **Empty (the default for `install.sh`, an agent running as a process on the host).** The
  container's port is published on `127.0.0.1` with a port Docker picks, and the agent connects
  there. Nothing outside the machine can reach it.
- **Set to a Docker network name (the Compose demo, where the agent is itself a container).** The
  throwaway container joins that network and the agent reaches it by container name. The API's
  `RECOVERY_NETWORK` only supplies this value when the demo seed enrolls its agent.

An agent needs access to the Docker socket in both cases (see the table above).

## Trust

The signature proves an operation came from your control plane. It does not limit what a
compromised control plane can ask for within the allowlist: back up any readable path to a
destination it chooses, or restore into any absolute directory as root. The gateway URL may be
`http://` for local use; use HTTPS anywhere else, because operations carry data keys and
database passwords.
