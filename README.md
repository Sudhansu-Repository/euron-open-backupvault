<p align="center">
  <img src="docs/assets/banner.svg" alt="Euron Open BackupVault: encrypted backups with recovery tests that prove you can restore" width="100%">
</p>

<p align="center">
  <img alt="Open source" src="https://img.shields.io/badge/open_source-%E2%9D%A4-818cf8?style=flat">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-3b82f6?style=flat"></a>
  <img alt="Python 3.12" src="https://img.shields.io/badge/Python-3.12-3776ab?style=flat&logo=python&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-async-009688?style=flat&logo=fastapi&logoColor=white">
  <img alt="Go agent" src="https://img.shields.io/badge/Go-agent-00add8?style=flat&logo=go&logoColor=white">
  <img alt="Next.js 15" src="https://img.shields.io/badge/Next.js-15-000000?style=flat&logo=nextdotjs&logoColor=white">
  <img alt="PostgreSQL 16" src="https://img.shields.io/badge/PostgreSQL-16-4169e1?style=flat&logo=postgresql&logoColor=white">
  <img alt="Terraform" src="https://img.shields.io/badge/IaC-Terraform-7b42bc?style=flat&logo=terraform&logoColor=white">
  <img alt="AWS" src="https://img.shields.io/badge/AWS-ready-ff9900?style=flat&logo=amazonwebservices&logoColor=white">
</p>

<p align="center">
  <a href="https://github.com/euron-sde-team/euron-open-backupvault/stargazers"><img alt="Star this repo" src="https://img.shields.io/github/stars/euron-sde-team/euron-open-backupvault?style=social&label=Star%20this%20repo"></a>
  <a href="https://github.com/euron-sde-team/euron-open-backupvault/fork"><img alt="Fork" src="https://img.shields.io/github/forks/euron-sde-team/euron-open-backupvault?style=social&label=Fork"></a>
  <a href="https://github.com/euron-sde-team/euron-open-backupvault/watchers"><img alt="Watch" src="https://img.shields.io/github/watchers/euron-sde-team/euron-open-backupvault?style=social&label=Watch"></a>
  <br>
  <a href="https://github.com/euron-sde-team/euron-open-backupvault/issues"><img alt="Open issues" src="https://img.shields.io/github/issues/euron-sde-team/euron-open-backupvault?style=flat&color=818cf8"></a>
  <a href="https://github.com/euron-sde-team/euron-open-backupvault/pulls"><img alt="PRs welcome" src="https://img.shields.io/badge/PRs-welcome-34d399?style=flat"></a>
  <a href="https://github.com/euron-sde-team/euron-open-backupvault/commits/main"><img alt="Last commit" src="https://img.shields.io/github/last-commit/euron-sde-team/euron-open-backupvault?style=flat&color=8b95a8"></a>
  <img alt="Runs locally with no AWS account" src="https://img.shields.io/badge/runs_locally-no_AWS_account_needed-0b0d1a?style=flat">
  <br>
  <a href="#built-by-the-team-behind-euron"><img alt="Built by the team behind Euron" src="https://img.shields.io/badge/built_by-Euron-4f46e5?style=flat"></a>
</p>

<p align="center">
  <b><a href="#-quickstart">Quickstart</a></b> ·
  <b><a href="#️-architecture">Architecture</a></b> ·
  <b><a href="#-explore-the-repository">Explore the repo</a></b> ·
  <b><a href="docs/guides/walkthrough.md">Walkthrough</a></b> ·
  <b><a href="docs/api/openapi.yaml">API reference</a></b> ·
  <b><a href="#️-deploy-to-aws">Deploy</a></b> ·
  <b><a href="docs/architecture/security.md">Security</a></b> ·
  <b><a href="#-documentation">Docs</a></b>
</p>

**Euron Open BackupVault** is an open-source, MIT-licensed, self-hosted backup and disaster
recovery platform, part of the open-source initiative of **ENGAGESPHERE TECHNOLOGY PRIVATE
LIMITED**. A small agent on your server dumps your databases and files, encrypts them before a
byte leaves the machine, and writes them to storage you control. BackupVault then verifies every
copy, test-restores backups into throwaway targets, and scores each protected resource by the
evidence that you can actually get the data back.

- **Encrypted on your server.** zstd, then AES-256-GCM in authenticated 1 MiB chunks, with a new
  data key for every run.
- **Recovery is tested, not assumed.** A real restore into a disposable database or directory,
  checked against table names, row counts, your own SQL checks and file hashes.
- **A score that does not flatter.** A backup that was never test-restored is never shown as
  recoverable.
- **No lock-in.** The `backupvault-restore` tool opens an artifact with only the file and your
  recovery key.

> [!IMPORTANT]
> This is release 0.1.0. Read [Known limitations](#known-limitations) before you trust it with
> production data, and always export and safely store your recovery key.

<p align="center">
  <img src="docs/assets/tour.gif" alt="Product tour: overview, backup jobs, a job's readiness score, a backup run, the Restore Center, servers, destinations, encryption keys, history, audit log and dark mode" width="100%">
</p>

> [!NOTE]
> Everything in the tour ran for real: Docker Compose on a laptop, with S3 and KMS emulated
> locally and provisioned by the same Terraform modules that build the AWS environments. The demo
> takes real dumps of real databases, stores them in three destinations, restores one into a
> second instance and runs real recovery tests. `make up && make demo` reproduces it.

<h3 align="center">Built by the team behind Euron</h3>

<p align="center">Euron Open BackupVault comes from the people who build these platforms. If you like how this repository is built, come and see what we build with it.</p>

<p align="center">
  <a href="https://euron.one"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/brand/euron-dark.svg"><img src="docs/assets/brand/euron-light.svg" alt="Euron: learn the latest technologies from industry experts. Visit euron.one" width="31%"></picture></a>
  <a href="https://euronsystems.com"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/brand/euron-systems-dark.svg"><img src="docs/assets/brand/euron-systems-light.svg" alt="Euron Systems: the SaaS platform for educators and creators. Visit euronsystems.com" width="31%"></picture></a>
  <a href="https://alphaeuron.com"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/brand/alpha-euron-dark.svg"><img src="docs/assets/brand/alpha-euron-light.svg" alt="Alpha Euron: where school kids grow creativity and tech skills with AI. Visit alphaeuron.com" width="31%"></picture></a>
</p>

<p align="center">
  <a href="https://www.instagram.com/euron_official"><img src="https://img.shields.io/badge/Instagram-E4405F?style=flat-square&logo=instagram&logoColor=white" alt="Instagram"></a>
  <a href="https://www.linkedin.com/company/euronone/posts/"><img src="https://img.shields.io/badge/LinkedIn-0A66C2?style=flat-square&logo=linkedin&logoColor=white" alt="LinkedIn"></a>
  <a href="https://x.com/euron712"><img src="https://img.shields.io/badge/X-000000?style=flat-square&logo=x&logoColor=white" alt="X"></a>
  <a href="https://www.youtube.com/@Euron-official"><img src="https://img.shields.io/badge/YouTube-FF0000?style=flat-square&logo=youtube&logoColor=white" alt="YouTube"></a>
  <a href="https://whatsapp.com/channel/0029VaeeJwq9RZAfPW9P2l07"><img src="https://img.shields.io/badge/WhatsApp_channel-25D366?style=flat-square&logo=whatsapp&logoColor=white" alt="WhatsApp channel"></a>
</p>

---

## 📚 Table of contents

- [Why BackupVault](#-why-backupvault)
- [At a glance](#-at-a-glance)
- [Screenshots](#️-screenshots)
- [Features](#-features)
- [Architecture](#️-architecture)
- [Tech stack](#-tech-stack)
- [Prerequisites](#-prerequisites)
- [Quickstart](#-quickstart)
- [Explore the repository](#-explore-the-repository)
- [API](#-api)
- [Configuration](#️-configuration)
- [Deploy to AWS](#️-deploy-to-aws)
- [Security model](#-security-model)
- [Testing](#-testing)
- [Documentation](#-documentation)
- [Roadmap](#️-roadmap)
- [FAQ](#-faq)
- [Contributing, security and license](#-contributing-security-and-license)

## 💡 Why BackupVault

A green "backup succeeded" light says nothing about whether the data can be recovered. Losses
usually show up at restore time: a key nobody kept, an artifact that rotted, a dump that never
restores, a retention rule that pruned the last good copy. BackupVault is built around those
four failures:

| Failure | What BackupVault does |
| --- | --- |
| Nobody kept the key | You export a recovery key and prove you hold it before it counts toward readiness |
| The stored copy rotted | Copies are re-read and every chunk authenticated; a damaged copy is repaired from a healthy one |
| The dump never restores | Scheduled recovery tests restore it for real and check the result |
| Retention deleted too much | A protected backup, the newest verified backup and the base of a kept incremental are never deleted by a policy |

## 📊 At a glance

| | |
| --- | --- |
| **Sources** | PostgreSQL, MySQL, MariaDB, SQLite, files and directories (full or incremental) |
| **Destinations** | Local or mounted path, S3-compatible bucket, SFTP; up to 8 per job |
| **Encryption** | AES-256-GCM, per-run data key wrapped by your recovery key |
| **Screens** | 16, plus sign-in |
| **Agent** | One static Go binary for linux/amd64 and linux/arm64, outbound connections only |
| **Infrastructure** | 9 Terraform modules, 3 environments (local emulator, AWS dev, AWS prod) |
| **Tests** | 137 unit (66 API, 41 web, 30 agent), 24 integration (run under 4 option combinations), 21 browser end-to-end |
| **Line coverage (API)** | 87% (unit and integration suites together) |
| **License** | MIT |

## 🖼️ Screenshots

<table>
  <tr>
    <td width="50%"><img src="docs/assets/screenshots/01-overview.png" alt="Overview"><br><sub><b>Overview.</b> Readiness per resource, recent runs, alerts and storage used.</sub></td>
    <td width="50%"><img src="docs/assets/screenshots/02-jobs.png" alt="Backup jobs"><br><sub><b>Backup jobs.</b> What is protected, how often, and how recoverable it is.</sub></td>
  </tr>
  <tr>
    <td><img src="docs/assets/screenshots/03-job-detail.png" alt="Job detail"><br><sub><b>Job.</b> The score broken into its evidence, and the recovery tests.</sub></td>
    <td><img src="docs/assets/screenshots/04-run-detail.png" alt="Backup run"><br><sub><b>Backup run.</b> Every stored copy, its checksum and the run log.</sub></td>
  </tr>
  <tr>
    <td><img src="docs/assets/screenshots/05-restore-center.png" alt="Restore Center"><br><sub><b>Restore Center.</b> Preview first, then confirm.</sub></td>
    <td><img src="docs/assets/screenshots/06-servers.png" alt="Servers"><br><sub><b>Servers.</b> Agents, their status and installed tools.</sub></td>
  </tr>
  <tr>
    <td><img src="docs/assets/screenshots/07-destinations.png" alt="Destinations"><br><sub><b>Destinations.</b> Where the encrypted copies live.</sub></td>
    <td><img src="docs/assets/screenshots/08-encryption.png" alt="Encryption keys"><br><sub><b>Encryption.</b> Keys, recovery-key export and proof of custody.</sub></td>
  </tr>
  <tr>
    <td><img src="docs/assets/screenshots/09-history.png" alt="Backup history"><br><sub><b>History.</b> Every run, including the failed ones.</sub></td>
    <td><img src="docs/assets/screenshots/10-audit-log.png" alt="Audit log"><br><sub><b>Audit log.</b> Who changed, restored or exported what.</sub></td>
  </tr>
  <tr>
    <td><img src="docs/assets/screenshots/11-overview-dark.png" alt="Dark mode"><br><sub><b>Dark mode.</b></sub></td>
    <td align="center"><img src="docs/assets/screenshots/12-overview-phone.png" alt="Phone" width="45%"><br><sub><b>Phone.</b> Responsive down to phone width.</sub></td>
  </tr>
</table>

## ✨ Features

<table>
<tr>
<td valign="top" width="50%">

#### 🔐 Encryption and keys
- Client-side AES-256-GCM with tamper, truncation and reorder detection.
- Key rotation keeps retired versions for restores.
- Recovery-key export (audited) and a custody drill against a real backup.
- Secrets sealed at rest with AWS KMS or a local master key, never returned by the API.

</td>
<td valign="top" width="50%">

#### 🗓️ Scheduling and retention
- Interval or five-field cron (UTC), optional daily backup window.
- Priority, bandwidth limit, compression level, retries with backoff.
- Retention by last N, daily, weekly, monthly and maximum age.
- Protect a backup from retention.

</td>
</tr>
<tr>
<td valign="top">

#### ✅ Proof of recovery
- Verification after each run and re-verification every 7 days by default.
- Automated repair of a missing or damaged copy from a healthy one.
- Recovery tests on demand or every N days.
- Recovery Readiness Score per job.

</td>
<td valign="top">

#### ♻️ Restore
- Into the same or a different database instance, or another server.
- Single files and directories; selected PostgreSQL tables (see limitations).
- Restore the newest backup at or before a chosen time.
- Download the encrypted archive; restore it with the standalone tool.

</td>
</tr>
<tr>
<td valign="top">

#### 👥 Teams
- Organizations with `viewer`, `operator` and `admin` roles.
- Append-only audit log, enforced by a database trigger.
- Sign-in rate limit and account lockout.

</td>
<td valign="top">

#### 📣 Operations
- Webhook, Slack, Discord and email notifications.
- Prometheus metrics, health and readiness probes, JSON logs.
- Optional OpenTelemetry tracing.

</td>
</tr>
</table>

## 🏗️ Architecture

<img src="docs/assets/diagrams/architecture.svg" alt="Architecture" width="100%">

The control plane stores metadata and sealed secrets. Agents move all backup data. The one
exception is **Download**, where the API streams an already encrypted artifact from the
destination to your browser without decrypting it.

<img src="docs/assets/diagrams/backup-pipeline.svg" alt="Backup pipeline and key hierarchy" width="100%">

<img src="docs/assets/diagrams/recovery-readiness.svg" alt="Recovery Readiness Score" width="100%">

<img src="docs/assets/diagrams/restore-flow.svg" alt="Restore flow: preview, confirm, execute" width="100%">

More: [high-level design](docs/architecture/HLD.md), [low-level design](docs/architecture/LLD.md),
[artifact format](docs/architecture/artifact-format.md), [agent](docs/architecture/agent.md).

## 🧰 Tech stack

| Layer | Choice |
| --- | --- |
| API, gateway, worker, CLI | Python 3.12, FastAPI, SQLAlchemy 2 (async), Alembic |
| Agent and restore tool | Go |
| Web | Next.js 15, React 19, TypeScript, Tailwind CSS, TanStack Query |
| Data | PostgreSQL 16, Redis 7 |
| Local AWS | Floci (S3, KMS, Secrets Manager) |
| Infrastructure | Docker Compose, Terraform (ECS Fargate, ALB, WAF, RDS, ElastiCache, S3, KMS) |

## 📋 Prerequisites

To try it: Docker with Compose v2, `make`, `bash` and `openssl`. The first start builds images
and pulls databases, so allow several minutes and a few gigabytes of disk. For development add
[uv](https://docs.astral.sh/uv/), Node 22 and pnpm 9; Go is optional (the Makefile uses a
container when it is missing).

## 🚀 Quickstart

```bash
git clone https://github.com/euron-sde-team/euron-open-backupvault.git
cd euron-open-backupvault
make up      # the whole stack on the local AWS emulator
make demo    # demo data with real backups; prints the logins
```

Open http://localhost:6310 and sign in as `priya.raman@northwind.example` with the password that
`make demo` prints.

| Service | URL |
| --- | --- |
| Dashboard | http://localhost:6310 |
| API docs | http://localhost:6330/docs |
| Agent gateway | http://localhost:6335 |
| Mailpit (captured email) | http://localhost:6325 |

`make down` stops the stack **and deletes its data**.

> [!WARNING]
> The Compose stack is a local demo, not a production deployment: it uses published demo database
> passwords, plain HTTP, and mounts your Docker socket into the demo server so recovery tests can
> start throwaway containers.

Full guide: [quickstart](docs/guides/quickstart-local.md). To protect your own server see the
[walkthrough](docs/guides/walkthrough.md).

### Restore without BackupVault

```bash
make agent-build    # binaries land in apps/agent/bin
export BACKUPVAULT_RECOVERY_KEY='BVRK1-...'
apps/agent/bin/backupvault-restore-linux-amd64 verify artifact.bva
apps/agent/bin/backupvault-restore-linux-amd64 extract --out ./restored artifact.bva
```

Keep a copy of this binary and your recovery key somewhere that does not depend on the server or
the control plane. Details: [operations](docs/guides/operations.md#disaster-recovery).

## 🔎 Explore the repository

```
apps/api/        FastAPI API, agent gateway, worker and CLI (package by domain), tests, migrations
apps/agent/      Go agent and the standalone backupvault-restore tool
apps/web/        Next.js dashboard
deploy/          Compose files and demo databases
infra/           Dockerfiles and Terraform (modules, local-floci, aws-dev, aws-prod)
e2e/             Playwright tests
scripts/         env generation, test helpers, sanitization, browser QA
docs/            architecture, guides, OpenAPI, diagrams
```

## 🔌 API

Sign in, then send the session token as a bearer token. The full contract is in
[docs/api/openapi.yaml](docs/api/openapi.yaml).

```bash
TOKEN=$(curl -s http://localhost:6330/api/v1/auth/login \
  -H 'content-type: application/json' \
  -d '{"email":"priya.raman@northwind.example","password":"<demo password>"}' | jq -r .session_token)
curl -s http://localhost:6330/api/v1/orgs -H "authorization: Bearer $TOKEN"
```

Errors have one shape: `{"error": {"code", "message", "details"}}`.

## ⚙️ Configuration

Settings come from environment variables and are validated at boot. With
`ENVIRONMENT=production` the services refuse to start with weak secrets, local key or log
storage, insecure cookies, wildcard CORS, non-HTTPS URLs or private webhook targets. Every
variable is listed in the [configuration reference](docs/guides/configuration.md).

## ☁️ Deploy to AWS

`infra/terraform/envs/aws-dev` and `aws-prod` describe ECS Fargate behind an ALB with WAF, RDS,
ElastiCache, S3, KMS, Secrets Manager, ECR and CloudWatch alarms. The project validates and
exercises them against an emulator and has not applied them to a real AWS account. Review cost
and settings before you do. Guide: [deploy to AWS](docs/guides/deploy-aws.md).

Production mode requires `KEY_MODE=kms`, so AWS KMS is part of the supported production setup.

## 🛡 Security model

- Agents connect outbound only and run a fixed list of 11 operations signed with an Ed25519 key
  pinned at enrollment.
- The agent runs as root, and a compromised control plane, or a malicious admin or operator, can
  make it read and overwrite files. Treat those roles as highly privileged.
- The control plane holds sealed copies of the recovery keys and database credentials. It is not
  a zero-knowledge system: protect it like your most sensitive server.
- Artifact headers are not encrypted and include the job and database names.

Read [security](docs/architecture/security.md) and the
[threat model](docs/architecture/threat-model.md).

### Known limitations

- **Selected-table restore is PostgreSQL only and takes `schema.table` names.** Rows, defaults,
  sequences, the primary key, unique and check constraints and indexes come back; **foreign keys
  do not**, because they point at tables that were not selected.
- **Restored files keep their full source path** under the target directory (restoring
  `/srv/app` into `/restore` gives `/restore/srv/app`). The restore preview says so; there is
  no "restore into this exact directory" option yet.
- **"Restore as of a time" picks a backup.** It restores the newest backup that finished at or
  before the time you choose and replays nothing on top: there is no point-in-time recovery.
- **Recovery tests of server databases start a Docker container on the server.** An agent
  installed with `install.sh` reaches it on a loopback port. That path is covered by unit tests
  against a fake Docker engine, not by an integration test on a stock host; the Compose demo
  exercises the by-container-name path. SQLite and file recovery tests do not use a container.
- **Free space is measured only when an admin tests a destination.** The `capacity.warning`
  notification and the overview alert use that last measurement; nothing re-measures on a schedule.
- **A job that still has stored backups cannot be deleted on its own.** Delete it together with
  its backups (protected backups block that), or delete the backups first.
- **A restore or recovery test whose worker died is failed, not resumed.** It is marked failed
  after its timeout plus five minutes; you run it again. Lost backup runs are requeued.
- **S3 artifacts** are uploaded in 8 MiB parts, so the S3 limit of 10,000 parts caps one
  compressed artifact at about 78 GiB.
- **File sources** are limited to 250,000 indexed entries each.
- **Sealing mode is permanent.** There is no tool to move from `KEY_MODE=local` to `kms`, or to
  change `LOCAL_MASTER_KEY`.
- **`/metrics` is open when `METRICS_TOKEN` is empty.** That is intended for local use;
  production refuses to boot without a token, and scrapers send it as a bearer token.

## 🧪 Testing

| Suite | What it covers | Command |
| --- | --- | --- |
| API unit (66) | retention, readiness, schedules, key format, production guard, operation allowlist | `make test` |
| Web unit (41) | formatting, roles, navigation, redirects | `make test` |
| Agent (30) | artifact format, tamper and wrong key, signed envelopes, file backups | `make agent-test` |
| Integration (24) | real PostgreSQL, MySQL, SQLite, S3, SFTP, a real agent, restores and recovery tests | `make test-integration` |
| Option matrix (4 runs) | storage local or S3, keys local or KMS | `make test-matrix` |
| Browser (21) | sign-in, dashboard, create a job, run a backup, history, restore safeguards, recovery tests, retention, roles, audit, the demo fleet | `make e2e` |
| Infrastructure | validate, tflint, checkov, apply and destroy against Floci | `make tf-validate tf-lint tf-security tf-aws-on-floci` |

[Testing guide](docs/guides/testing.md)

## 📖 Documentation

| Architecture | Guides |
| --- | --- |
| [High-level design](docs/architecture/HLD.md) | [Quickstart (local)](docs/guides/quickstart-local.md) |
| [Low-level design](docs/architecture/LLD.md) | [Walkthrough](docs/guides/walkthrough.md) |
| [Data model](docs/architecture/data-model.md) | [Configuration reference](docs/guides/configuration.md) |
| [Agent](docs/architecture/agent.md) | [Deploy to AWS](docs/guides/deploy-aws.md) |
| [Artifact format and keys](docs/architecture/artifact-format.md) | [Local against real AWS](docs/guides/local-with-aws.md) |
| [Recovery readiness](docs/architecture/recovery-readiness.md) | [Operations runbook](docs/guides/operations.md) |
| [Retention, verification, repair](docs/architecture/retention-and-verification.md) | [Testing](docs/guides/testing.md) |
| [Security](docs/architecture/security.md) | [Troubleshooting](docs/guides/troubleshooting.md) |
| [Threat model](docs/architecture/threat-model.md) | [API reference (OpenAPI)](docs/api/openapi.yaml) |
| [Decision records](docs/architecture/adr/) | [Changelog](CHANGELOG.md) |

## 🗺️ Roadmap

Not built in 0.1.0:

- MongoDB and Redis connectors
- Point-in-time recovery from WAL and binlogs
- Content-defined deduplication
- Immutable storage beyond what a destination already enforces
- Google Cloud Storage and Azure Blob adapters
- Kubernetes
- SSO and MFA
- Fixes for the [known limitations](#known-limitations)

Have an idea? [Open a feature request](https://github.com/euron-sde-team/euron-open-backupvault/issues/new/choose).

## ❓ FAQ

<details>
<summary><b>What if I lose the recovery key?</b></summary>

While the control plane, its database and its sealing key are intact, an admin can export the
recovery key again. If the control plane is lost too, the backups cannot be opened by anyone.
</details>

<details>
<summary><b>Does the control plane see my data?</b></summary>

It does not receive plaintext: agents encrypt on the server. It does hold the keys (sealed) and
the database credentials, and it stores metadata such as table names, row counts and file paths.
</details>

<details>
<summary><b>Does a "local" destination protect me if the server dies?</b></summary>

Only if the path is a mount that lives elsewhere. Otherwise add an S3 or SFTP destination.
</details>

<details>
<summary><b>Do I need an AWS account to try it?</b></summary>

No. `make up` runs everything in Docker with S3 and KMS on an emulator.
</details>

## 🤝 Contributing, security and license

Contributions are welcome: read [CONTRIBUTING.md](CONTRIBUTING.md) and the
[code of conduct](CODE_OF_CONDUCT.md). Report security issues privately as described in
[SECURITY.md](SECURITY.md).

Released under the [MIT License](LICENSE). Copyright (c) 2026 ENGAGESPHERE TECHNOLOGY PRIVATE
LIMITED and the Euron Open BackupVault contributors.
