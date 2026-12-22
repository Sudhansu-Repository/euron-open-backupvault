#!/bin/sh
# Creates the backup user (password login) and an SFTP-only SSH daemon. Host keys live in a
# volume so the key a client pinned stays valid across restarts.
set -eu
: "${SFTP_USER:=backup}"
: "${SFTP_PASSWORD:?SFTP_PASSWORD is required}"
id "$SFTP_USER" >/dev/null 2>&1 || adduser -D -s /sbin/nologin "$SFTP_USER"
echo "$SFTP_USER:$SFTP_PASSWORD" | chpasswd 2>/dev/null
mkdir -p "/home/$SFTP_USER/backups" /etc/ssh/keys
chown "$SFTP_USER:$SFTP_USER" "/home/$SFTP_USER/backups"
[ -f /etc/ssh/keys/ssh_host_ed25519_key ] || ssh-keygen -q -t ed25519 -N '' -f /etc/ssh/keys/ssh_host_ed25519_key
cat > /etc/ssh/sshd_config <<CFG
Port 22
HostKey /etc/ssh/keys/ssh_host_ed25519_key
PasswordAuthentication yes
PermitRootLogin no
AllowUsers $SFTP_USER
Subsystem sftp internal-sftp
ForceCommand internal-sftp
ChrootDirectory none
X11Forwarding no
AllowTcpForwarding no
CFG
passwd -u "$SFTP_USER" >/dev/null 2>&1 || true
exec /usr/sbin/sshd -D -e
