# syntax=docker/dockerfile:1.7
# ─────────────────────────────────────────────────────────────────────────────
# A stand-in for a customer's server: the real BackupVault agent and the real database
# client tools (pg_dump, mysqldump, sqlite3) it drives. The demo stack runs one as
# server-1; the test profile runs another as host-test. Nothing here is mocked: it is the
# same agent binary the installer downloads onto a real server.
#   docker build -f infra/docker/host.Dockerfile -t backupvault-host .
# ─────────────────────────────────────────────────────────────────────────────
ARG GO_IMAGE=golang:1.26.11-alpine
ARG DEBIAN_IMAGE=debian:bookworm-slim

FROM ${GO_IMAGE} AS agent
WORKDIR /src
COPY apps/agent/ ./
ARG TARGETARCH
ARG AGENT_VERSION=0.1.0
RUN --mount=type=cache,target=/root/.cache/go-build \
    for cmd in backupvault-agent backupvault-restore; do \
      CGO_ENABLED=0 GOOS=linux GOARCH=${TARGETARCH} go build -trimpath \
        -ldflags "-s -w -X main.version=${AGENT_VERSION}" -o /out/$cmd ./cmd/$cmd || exit 1; \
    done

FROM ${DEBIAN_IMAGE}
ENV DEBIAN_FRONTEND=noninteractive TZ=UTC
# PostgreSQL's own client (17 reads and dumps every server back to 9.2; the distribution's
# older one refuses a newer server) and the MariaDB/MySQL client.
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl gnupg sqlite3 mariadb-client tini netcat-openbsd \
 && install -d /usr/share/postgresql-common/pgdg \
 && curl -fsSL https://www.postgresql.org/media/keys/ACCC4CF8.asc -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc \
 && echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt bookworm-pgdg main" > /etc/apt/sources.list.d/pgdg.list \
 && apt-get update && apt-get install -y --no-install-recommends postgresql-client-17 \
 && rm -rf /var/lib/apt/lists/*
COPY --from=agent /out/backupvault-agent /out/backupvault-restore /usr/local/bin/
COPY infra/docker/host-entrypoint.sh /usr/local/bin/host-entrypoint
COPY deploy/demo/seed-host-data.sh /usr/local/bin/seed-host-data
RUN chmod 755 /usr/local/bin/host-entrypoint /usr/local/bin/seed-host-data \
 && mkdir -p /etc/backupvault /var/lib/backupvault /vault /srv/app /srv/data
ENTRYPOINT ["/usr/bin/tini", "--", "/usr/local/bin/host-entrypoint"]
