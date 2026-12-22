# Testing

| Command | Runs | Needs |
| --- | --- | --- |
| `make lint` | golangci-lint, ruff check and format, eslint | Docker, uv, pnpm |
| `make typecheck` | `mypy --strict`, `tsc` | uv, pnpm |
| `make test` | Go tests, API unit tests, Vitest; no database | uv, pnpm, Go or Docker |
| `make test-integration` | unit and integration suites with coverage against real services | Docker |
| `make test-matrix` | integration suite for storage local or S3 by keys local or KMS | Docker |
| `make openapi` | regenerates `docs/api/openapi.yaml`; a unit test fails on drift | uv |
| `make e2e` | Playwright against `make up && make demo` | Docker, pnpm |
| `make sanitize` | secrets, account ids, env files, banned dash characters | |
| `make tf-validate tf-lint tf-security` | Terraform checks | Docker or terraform |
| `make tf-aws-on-floci` | plan, apply, re-plan and destroy `aws-dev` on a throwaway emulator | Docker |

The integration harness runs the API, gateway and worker in the test process and installs a real
agent with the real `install.sh` on a test container. It refuses a database whose name does not
contain `test`.

Install web dependencies first: `cd apps/web && pnpm install`.
