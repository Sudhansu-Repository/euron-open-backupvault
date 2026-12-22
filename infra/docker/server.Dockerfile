# syntax=docker/dockerfile:1.7
# ─────────────────────────────────────────────────────────────────────────────
# The control plane in one image: the dashboard API, the agent gateway, the worker and the
# CLI. The server agent is compiled here too (static, linux/amd64 and linux/arm64) and
# shipped inside the image, so the installer downloads a binary that was built from this
# exact commit.
#   docker build -f infra/docker/server.Dockerfile --target api -t backupvault-api .
# Build context: the repository root (BuildKit reads server.Dockerfile.dockerignore).
# ─────────────────────────────────────────────────────────────────────────────
ARG PYTHON_IMAGE=python:3.12.13-slim-bookworm
ARG GO_IMAGE=golang:1.26.11-alpine

FROM ${GO_IMAGE} AS agent
WORKDIR /src
COPY apps/agent/ ./
ARG AGENT_VERSION=0.1.0
RUN --mount=type=cache,target=/root/.cache/go-build \
    for arch in amd64 arm64; do \
      for cmd in backupvault-agent backupvault-restore; do \
        CGO_ENABLED=0 GOOS=linux GOARCH=$arch go build -trimpath \
          -ldflags "-s -w -X main.version=${AGENT_VERSION}" \
          -o /out/$cmd-linux-$arch ./cmd/$cmd || exit 1; \
      done; \
    done

FROM ghcr.io/astral-sh/uv:0.9.17 AS uv

FROM ${PYTHON_IMAGE} AS build
COPY --from=uv /uv /uvx /bin/
ARG UV_CONCURRENT_DOWNLOADS=8
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv UV_HTTP_TIMEOUT=300 \
    UV_CONCURRENT_DOWNLOADS=${UV_CONCURRENT_DOWNLOADS}
WORKDIR /src
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=apps/api/uv.lock,target=uv.lock \
    --mount=type=bind,source=apps/api/pyproject.toml,target=pyproject.toml \
    uv sync --frozen --no-dev --no-install-project
COPY apps/api/pyproject.toml apps/api/uv.lock apps/api/README.md ./
COPY apps/api/src src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-editable

# The standalone restore tool and a copy of the agent, for the host image to take.
FROM scratch AS agent-binaries
COPY --from=agent /out /out

FROM ${PYTHON_IMAGE} AS api
ENV PATH=/opt/venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 TZ=UTC PORT=8080 \
    AGENT_BINARIES_DIR=/app/agent-bin
# tini reaps zombies and forwards SIGTERM so the worker finishes the run it is working on.
RUN apt-get update && apt-get install -y --no-install-recommends tini ca-certificates \
 && rm -rf /var/lib/apt/lists/* \
 && groupadd --system --gid 10001 backupvault \
 && useradd --system --uid 10001 --gid backupvault --home-dir /app --no-create-home \
      --shell /usr/sbin/nologin backupvault \
 && mkdir -p /data/objects /vault /enroll && chown backupvault:backupvault /data/objects /vault /enroll
COPY --from=build /opt/venv /opt/venv
COPY --from=agent /out /app/agent-bin
WORKDIR /app
USER 10001:10001
HEALTHCHECK --interval=15s --timeout=3s --start-period=30s --retries=3 \
  CMD python -c "import os, sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:%s/healthz' % os.environ.get('PORT', '8080'), timeout=2).status == 200 else 1)"
ENTRYPOINT ["/usr/bin/tini", "--", "backupvault"]
# 8080 api, 8081 agent gateway, 9464 worker /metrics
EXPOSE 8080 8081 9464
CMD ["serve", "--host", "0.0.0.0", "--port", "8080"]
