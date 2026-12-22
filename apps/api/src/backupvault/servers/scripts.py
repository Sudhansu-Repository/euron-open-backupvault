"""The agent installer, served by the gateway as ``install.sh?token=...``.

It downloads the agent for the machine's architecture from the gateway, writes the
configuration (0600) with the one-time enrollment token, and installs a systemd unit. With
``BACKUPVAULT_NO_SERVICE=1`` it stops after writing the files, for hosts that supervise
processes some other way (containers, other init systems).
"""

from __future__ import annotations

import shlex


def install_script(*, gateway_url: str, enrollment_token: str, server_id: str) -> str:
    g, t, s = shlex.quote(gateway_url), shlex.quote(enrollment_token), shlex.quote(server_id)
    return f"""#!/bin/sh
# Euron Open BackupVault agent installer. Read it before you run it: it only downloads the
# agent from your own BackupVault, writes /etc/backupvault/agent.json and a systemd unit.
set -eu

GATEWAY={g}
TOKEN={t}
SERVER_ID={s}

if [ "$(id -u)" -ne 0 ]; then
  echo "run this as root (for example: ... | sudo sh)" >&2
  exit 1
fi

case "$(uname -m)" in
  x86_64|amd64) ARCH=amd64 ;;
  aarch64|arm64) ARCH=arm64 ;;
  *) echo "unsupported architecture: $(uname -m)" >&2; exit 1 ;;
esac

mkdir -p /usr/local/bin /etc/backupvault /var/lib/backupvault
chmod 700 /var/lib/backupvault

echo "downloading the agent (linux-$ARCH)..."
if command -v curl >/dev/null 2>&1; then
  curl -fsSL "$GATEWAY/agent/v1/download/linux-$ARCH" -o /usr/local/bin/backupvault-agent.new
else
  wget -q -O /usr/local/bin/backupvault-agent.new "$GATEWAY/agent/v1/download/linux-$ARCH"
fi
chmod 755 /usr/local/bin/backupvault-agent.new
mv /usr/local/bin/backupvault-agent.new /usr/local/bin/backupvault-agent

umask 077
cat > /etc/backupvault/agent.json <<EOF2
{{
  "gateway_url": "$GATEWAY",
  "enrollment_token": "$TOKEN",
  "server_id": "$SERVER_ID",
  "data_dir": "/var/lib/backupvault"
}}
EOF2

if [ "${{BACKUPVAULT_NO_SERVICE:-}}" = "1" ] || ! command -v systemctl >/dev/null 2>&1; then
  echo "agent installed. Start it with: backupvault-agent run --config /etc/backupvault/agent.json"
  exit 0
fi

cat > /etc/systemd/system/backupvault-agent.service <<'EOF2'
[Unit]
Description=Euron Open BackupVault agent
After=network-online.target
Wants=network-online.target

[Service]
ExecStart=/usr/local/bin/backupvault-agent run --config /etc/backupvault/agent.json
Restart=always
RestartSec=5
User=root

[Install]
WantedBy=multi-user.target
EOF2
systemctl daemon-reload
systemctl enable --now backupvault-agent
echo "the agent is running and will enroll within seconds: check the Servers page."
"""
