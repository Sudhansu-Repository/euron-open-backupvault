#!/usr/bin/env bash
# Write deploy/compose/.env with random, local-only secrets (once; never overwrites).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
f="$ROOT/deploy/compose/.env"
if [[ -f "$f" ]]; then
  echo "deploy/compose/.env exists (delete it to regenerate)"
  exit 0
fi
rand() { openssl rand -base64 48 | tr -d '/+=\n' | cut -c1-"$1"; }
umask 077
# The signing secrets must differ (the API refuses to boot otherwise); independent draws
# of 64 characters always do. The demo password has upper and lower case letters and a
# digit, as the API's password policy requires.
cat > "$f" <<ENV
SESSION_SECRET=$(rand 64)
LOCAL_MASTER_KEY=$(rand 64)
BACKUPVAULT_DEMO_PASSWORD=Vault-$(rand 10)-7
BACKUPVAULT_SFTP_PASSWORD=$(rand 24)
ENV
echo "wrote deploy/compose/.env"
