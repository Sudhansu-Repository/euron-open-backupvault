# Contributing

Thanks for helping improve Euron Open BackupVault.

## Ground rules

- Open an issue first for anything larger than a bug fix or a docs tweak.
- One concern per pull request.
- Security issues go through private reporting, never a public issue. See [SECURITY.md](SECURITY.md).
- By contributing you agree your work is released under the [MIT License](LICENSE).

## Development setup

Docker, Python 3.12 with [uv](https://docs.astral.sh/uv/), Node 22 and pnpm 9. Go is optional:
the Makefile uses a pinned container when `go` is not installed.

```bash
make up
make demo
cd apps/web && pnpm install
```

## Before you open a pull request

```bash
make lint typecheck test
make test-integration                  # API, gateway, worker, agent or database changes
make test-matrix                       # storage, sealing or log archiving
make e2e                               # dashboard flows
make tf-validate tf-lint tf-security tf-aws-on-floci   # infra/terraform
make openapi                           # endpoint changes (drift is tested)
make sanitize
```

## Conventions

- **Package by domain.** HTTP in `router.py`, rules in `service.py`, contract in `schemas.py`.
  A domain calls another domain's service.
- **Tenant scoping is structural.** Use `ScopedRepository` from `core/scope.py`. Outside the
  caller's organization answers 404.
- **The agent allowlist** lives in `apps/agent/internal/ops` and `agents/models.py`; a unit test
  keeps them identical. There is no general command operation and there will not be one.
- **The artifact format is a contract.** `backupvault-restore` must keep reading old artifacts;
  change the Go and Python key code together.
- **Secrets never reach a log.** Pass run output through `logs/redaction.py`.
- **Configuration** goes in `core/config.py` and [the reference](docs/guides/configuration.md);
  unsafe values are refused by `Settings.problems()`.
- **Database changes are new Alembic revisions.** Never edit an applied one.
- **Caching changes** update the table in [HLD](docs/architecture/HLD.md).
- ruff, `mypy --strict`, ESLint, TypeScript strict, gofmt and golangci-lint. No em or en dash
  characters anywhere (checked by `make sanitize`).

## Commit messages

Imperative, with an optional scope, for example `agent: refuse an unpinned host key`.

## Decisions

Significant decisions live in [docs/architecture/adr](docs/architecture/adr/). Add a new record
rather than rewriting an old one.
