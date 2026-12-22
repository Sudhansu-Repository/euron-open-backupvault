#!/bin/sh
# Starts the agent on the stand-in server once its enrollment file appears. On a real
# server, install.sh writes /etc/backupvault/agent.json and a systemd unit; here the demo
# seed drops the same file into a shared volume.
set -eu
name="${BACKUPVAULT_SERVER_NAME:-app-1}"
seed-host-data
while [ ! -s /etc/backupvault/agent.json ]; do
  if [ -s "/enroll/${name}.json" ]; then
    cp "/enroll/${name}.json" /etc/backupvault/agent.json
    chmod 600 /etc/backupvault/agent.json
    break
  fi
  sleep 2
done
exec backupvault-agent run --config /etc/backupvault/agent.json
