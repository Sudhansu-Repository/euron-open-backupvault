# Euron Open BackupVault: developer entry points. `make` lists every target.
SHELL := /usr/bin/env bash
.DEFAULT_GOAL := help

COMPOSE_DIR := deploy/compose
BASE        := docker compose --env-file $(COMPOSE_DIR)/.env -f $(COMPOSE_DIR)/compose.yaml
FLOCI       := $(BASE) -f $(COMPOSE_DIR)/compose.floci.yaml
AWS_LOCAL   := $(BASE) -f $(COMPOSE_DIR)/compose.aws.yaml
API         := cd apps/api &&
WEB         := cd apps/web &&
GO_IMAGE    := golang:1.26.11-alpine
GOLINT      := golangci/golangci-lint:v2.15.0-alpine
TF_IMAGE    := hashicorp/terraform:1.16.6
TF_ENVS     := local-floci aws-dev aws-prod
# Use local go and terraform when installed, otherwise pinned containers (caches in named
# volumes, so repeated runs do not download modules or providers again).
GO          := $(shell command -v go >/dev/null 2>&1 && echo "cd apps/agent && go" || echo "docker run --rm -v $(CURDIR)/apps/agent:/src -w /src -v backupvault-go-cache:/root/.cache -v backupvault-go-mod:/go/pkg $(GO_IMAGE) go")
TF          := $(shell command -v terraform >/dev/null 2>&1 && echo terraform || echo docker run --rm -v $(CURDIR)/infra:/infra -v backupvault-tf-plugins:/plugins -e TF_PLUGIN_CACHE_DIR=/plugins -w /infra/terraform $(TF_IMAGE))
TF_ROOT     := $(shell command -v terraform >/dev/null 2>&1 && echo infra/terraform || echo /infra/terraform)
ENV         ?= aws-dev
# Host ports, overridable in deploy/compose/.env (the same variables compose reads;
# defaults match docs/PLAN.md "Ports (project 23, base 6300)").
envport      = $(or $(shell grep -s '^$(1)=' $(COMPOSE_DIR)/.env | cut -d= -f2),$(2))
WEB_PORT     = $(call envport,BACKUPVAULT_WEB_PORT,6310)
API_PORT     = $(call envport,BACKUPVAULT_API_PORT,6330)
GATEWAY_PORT = $(call envport,BACKUPVAULT_GATEWAY_PORT,6335)
PG_PORT      = $(call envport,BACKUPVAULT_PG_PORT,6342)
REDIS_PORT   = $(call envport,BACKUPVAULT_REDIS_PORT,6379)
FLOCI_PORT   = $(call envport,BACKUPVAULT_FLOCI_PORT,6366)
MAILPIT_PORT = $(call envport,BACKUPVAULT_MAILPIT_PORT,6325)
# The seeded demo login's password (published, not a secret): the seed, e2e and qa use it.
DEMO_PW      = $(shell grep -s '^BACKUPVAULT_DEMO_PASSWORD=' $(COMPOSE_DIR)/.env | cut -d= -f2)
# The integration suite's own database and Redis index (never the app's own).
TEST_ENV     = TEST_DATABASE_URL=postgresql+asyncpg://backupvault:backupvault@localhost:$(PG_PORT)/backupvault_test \
               TEST_REDIS_URL=redis://localhost:$(REDIS_PORT)/15 \
               TEST_AWS_ENDPOINT=http://localhost:$(FLOCI_PORT) TEST_KMS_KEY_ID=alias/backupvault-local

.PHONY: help env up up-aws down logs ps demo test test-integration test-matrix e2e qa screenshots \
        lint typecheck agent-lint agent-test agent-build build openapi sanitize \
        tf-fmt tf-validate tf-lint tf-security tf-aws-on-floci clean

help: ## Show this help
	@awk 'BEGIN {FS = ":.*##"; printf "\nUsage: make \033[36m<target>\033[0m\n\n"} /^[a-zA-Z0-9_-]+:.*##/ { printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2 }' $(MAKEFILE_LIST)

# --- Local ---------------------------------------------------------------------

env: ## Generate deploy/compose/.env with random local-only secrets
	@scripts/gen-local-env.sh

up: env ## Start everything on emulated AWS (Floci), provisioned by the same Terraform as production
	$(FLOCI) up -d --build --wait
	@echo ""
	@echo "  dashboard     http://localhost:$(WEB_PORT)"
	@echo "  api docs      http://localhost:$(API_PORT)/docs"
	@echo "  agent gateway http://localhost:$(GATEWAY_PORT)"
	@echo "  mailpit       http://localhost:$(MAILPIT_PORT)"
	@echo ""
	@echo "  Next: make demo   (protects the demo databases and files, restores one, and proves it)"

up-aws: env ## Start the stack against real AWS resources (needs deploy/compose/.env.aws)
	@test -f $(COMPOSE_DIR)/.env.aws || { echo "copy $(COMPOSE_DIR)/.env.aws.example to .env.aws first"; exit 1; }
	$(AWS_LOCAL) up -d --build --wait

demo: ## Seed Northwind Labs: real backups to three destinations, a restore and recovery tests; prints the logins
	$(FLOCI) exec -T api backupvault seed
	@$(FLOCI) exec -T -e BACKUPVAULT_ADMIN_PASSWORD='$(DEMO_PW)' api backupvault create-admin --email qa-instance-admin@northwind.example --name "Instance Admin" >/dev/null
	@echo ""
	@echo "  Sign in at http://localhost:$(WEB_PORT) with a login above"

down: ## Stop the stack and delete its data (the Terraform provider cache survives)
	-$(FLOCI) --profile test down --remove-orphans --volumes
	-$(AWS_LOCAL) down --remove-orphans 2>/dev/null

logs: ## Tail logs (SERVICE=api|gateway|worker|web|server-1|...)
	$(FLOCI) logs -f --tail 100 $(SERVICE)

ps: ## Show stack status
	$(FLOCI) ps

# --- Quality ---------------------------------------------------------------------

lint: agent-lint ## Lint the API (ruff), the web app (eslint) and the agent (golangci-lint)
	$(API) uv run ruff check src tests && uv run ruff format --check src tests
	$(WEB) pnpm lint

typecheck: ## Typecheck the API (mypy --strict) and the web app (tsc)
	$(API) uv run mypy --strict src
	$(WEB) pnpm typecheck

agent-lint: ## gofmt, go vet and golangci-lint on the server agent
	docker run --rm -v $(CURDIR)/apps/agent:/src -w /src -v backupvault-golint-cache:/root/.cache $(GOLINT) golangci-lint run ./...

agent-test: ## The server agent's Go tests
	$(GO) test -race=false -count=1 ./...

agent-build: ## Static agent and restore binaries for linux/amd64 and linux/arm64 into apps/agent/bin
	docker run --rm -v $(CURDIR)/apps/agent:/src -w /src -v backupvault-go-cache:/root/.cache $(GO_IMAGE) sh -c \
	  'for a in amd64 arm64; do for c in backupvault-agent backupvault-restore; do CGO_ENABLED=0 GOOS=linux GOARCH=$$a go build -trimpath -ldflags "-s -w" -o bin/$$c-linux-$$a ./cmd/$$c || exit 1; done; done'

test: agent-test ## Unit tests: API (pytest), web (vitest), agent (go test). No database, no network
	$(API) uv run pytest tests/unit -q
	$(WEB) pnpm test

test-integration: ## Integration tests: real Postgres, MySQL, SQLite, SFTP, S3, an agent and real restores (started if needed)
	@scripts/test-db.sh
	$(API) $(TEST_ENV) uv run pytest tests -q --cov --cov-report=term-missing:skip-covered

test-matrix: ## Integration tests under every backend BackupVault branches on: storage local|S3, keys local|KMS (via Floci)
	@scripts/test-matrix.sh

e2e: ## Browser end-to-end tests (Playwright) against the running stack (make up && make demo)
	$(FLOCI) --profile test up -d --wait host-test
	cd e2e && pnpm install --frozen-lockfile && pnpm exec playwright install chromium && \
	  WEB_URL=http://localhost:$(WEB_PORT) API_URL=http://localhost:$(API_PORT) \
	  GATEWAY_URL=http://localhost:$(GATEWAY_PORT) MAILPIT_URL=http://localhost:$(MAILPIT_PORT) \
	  E2E_PASSWORD='$(DEMO_PW)' pnpm test

qa: ## Browser QA sweep (Puppeteer): every page, light and dark, desktop and phone
	cd scripts/qa && pnpm install --frozen-lockfile && QA_BASE=http://localhost:$(WEB_PORT) QA_PASSWORD='$(DEMO_PW)' node qa.mjs

screenshots: ## Curated screenshots (docs/assets/screenshots) and the tour GIF, from the seeded stack
	cd scripts/qa && pnpm install --frozen-lockfile && QA_BASE=http://localhost:$(WEB_PORT) QA_PASSWORD='$(DEMO_PW)' node screenshots.mjs && ./make-tour.sh

build: ## Build the container images (control plane with the agent inside, web, stand-in server, SFTP)
	$(FLOCI) build

openapi: ## Regenerate docs/api/openapi.yaml from the FastAPI app
	@mkdir -p docs/api
	$(API) uv run backupvault openapi > ../../docs/api/openapi.yaml

sanitize: ## Scan committable files for credentials, cloud identifiers and em/en dashes
	@scripts/check-sanitization.sh

# --- Terraform ---------------------------------------------------------------------

tf-fmt: ## Format all Terraform
	$(TF) fmt -recursive $(TF_ROOT)

tf-validate: ## terraform validate every environment (no backend, no credentials)
	@for env in $(TF_ENVS); do \
	  echo "== $$env"; \
	  $(TF) -chdir=$(TF_ROOT)/envs/$$env init -backend=false -input=false -no-color >/dev/null && \
	  $(TF) -chdir=$(TF_ROOT)/envs/$$env validate -no-color || exit 1; \
	done

tf-lint: ## tflint every module and environment (plugins cached in a docker volume)
	docker run --rm -v $(CURDIR)/infra:/infra -v backupvault-tflint:/plugins -e TFLINT_PLUGIN_DIR=/plugins -w /infra/terraform ghcr.io/terraform-linters/tflint:v0.64.0 --init
	docker run --rm -v $(CURDIR)/infra:/infra -v backupvault-tflint:/plugins -e TFLINT_PLUGIN_DIR=/plugins -w /infra/terraform ghcr.io/terraform-linters/tflint:v0.64.0 --recursive --format compact

tf-security: ## checkov policy scan of the Terraform (any unskipped finding fails; every skip carries its reason inline)
	docker run --rm -v $(CURDIR)/infra:/infra -w /infra/terraform bridgecrew/checkov:3.3.30 -d . --config-file .checkov.yaml

tf-aws-on-floci: ## Plan, apply, re-plan and destroy the full aws-dev environment against a throwaway Floci (port 6396)
	@scripts/tf-aws-on-floci.sh

clean: ## Remove build output and caches
	rm -rf apps/web/.next apps/api/.pytest_cache apps/api/.mypy_cache apps/api/.ruff_cache apps/api/.coverage \
	  apps/agent/bin e2e/test-results e2e/playwright-report scripts/qa/output
