# A small real SFTP server (OpenSSH) for the off-site destination of the demo and the tests.
FROM alpine:3.21
RUN apk add --no-cache openssh-server netcat-openbsd \
 && ssh-keygen -A \
 && mkdir -p /var/run/sshd
COPY infra/docker/sftp-entrypoint.sh /usr/local/bin/sftp-entrypoint
RUN chmod 755 /usr/local/bin/sftp-entrypoint
EXPOSE 22
ENTRYPOINT ["/usr/local/bin/sftp-entrypoint"]
