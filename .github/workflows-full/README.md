# Full CI pipeline (opt-in)

These workflows are the complete quality pipeline. They are kept outside `.github/workflows/`, so
they do **not** run on the upstream repository. Only the fast
[`checks`](../workflows/checks.yml) workflow (sanitization, gitleaks, lint, typecheck and unit
tests for the API, web app and agent) runs there.

| Workflow | What it runs |
| --- | --- |
| [`ci.yml`](ci.yml) | Sanitization and OpenAPI drift; the agent's `go test` with the race detector; `make test-integration` and `make test-matrix` (real databases, SFTP, S3, a real agent, restores and recovery tests) |
| [`security.yml`](security.yml) | gitleaks over full history, CodeQL (Python, TypeScript, Go), pip-audit, pnpm audit, govulncheck |
| [`terraform.yml`](terraform.yml) | fmt and validate, tflint, checkov, and `aws-dev` applied and destroyed against Floci |
| [`docker.yml`](docker.yml) | Multi-arch builds of the control-plane, web and demo server images |
| [`e2e.yml`](e2e.yml) | `make up`, `make demo`, Playwright and the Puppeteer QA sweep |

The integration and e2e workflows mount the runner's Docker socket into the demo and test
servers, which start throwaway database containers.

To enable them in your fork:

```bash
git mv .github/workflows-full/*.yml .github/workflows/
```
