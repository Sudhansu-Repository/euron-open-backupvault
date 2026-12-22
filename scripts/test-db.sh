#!/usr/bin/env bash
# Make sure everything the integration suite talks to is running: Postgres, Redis, the demo
# source and target databases (PostgreSQL and MySQL), MariaDB, the SFTP and RustFS
# destinations, the Mailpit mail catcher, and host-test (a real host with the agent's tools,
# on which the suite installs a real agent with the real install.sh). Reuses the Compose
# services when the stack is up; otherwise starts just those. Tests never use a
# host-installed Postgres, Redis or database client.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ENV_FILE="$ROOT/deploy/compose/.env"
"$ROOT/scripts/gen-local-env.sh" >/dev/null
DC=(docker compose --env-file "$ENV_FILE" -f "$ROOT/deploy/compose/compose.yaml" --profile test)
"${DC[@]}" build host-test sftp >/dev/null
"${DC[@]}" up -d --wait postgres redis pg-source pg-target mysql-source mysql-target mariadb-source rustfs sftp mailpit
"${DC[@]}" up -d host-test
# The agent binaries the in-process gateway serves to install.sh, built from this checkout
# (the API image builds the same ones).
mkdir -p "$ROOT/apps/api/.data/agent-bin"
docker run --rm -v "$ROOT/apps/agent:/src:ro" -v "$ROOT/apps/api/.data/agent-bin:/out" \
  -v backupvault-go-cache:/root/.cache -v backupvault-go-mod:/go/pkg -w /src golang:1.26.11-alpine sh -c \
  'for a in amd64 arm64; do CGO_ENABLED=0 GOOS=linux GOARCH=$a go build -trimpath -ldflags "-s -w" -o /out/backupvault-agent-linux-$a ./cmd/backupvault-agent || exit 1; done'
# The integration suite's own database, never the app's.
PG="$("${DC[@]}" ps -q postgres)"
docker exec -e PGPASSWORD=backupvault "$PG" psql -U backupvault -d backupvault -tc \
  "SELECT 1 FROM pg_database WHERE datname='backupvault_test'" | grep -q 1 \
  || docker exec -e PGPASSWORD=backupvault "$PG" psql -U backupvault -d backupvault -c "CREATE DATABASE backupvault_test" >/dev/null
