#!/usr/bin/env bash
set -euo pipefail
: "${WORKSTATION_PASSWORD:?Supply the desktop password through a Secret}"
: "${IDE_NAME:?The image must declare IDE_NAME}"
[[ "$WORKSTATION_PASSWORD" != *$'\n'* && "$WORKSTATION_PASSWORD" != *:* ]] || exit 1
printf 'root:%s\n' "$WORKSTATION_PASSWORD" | chpasswd
unset WORKSTATION_PASSWORD
printf 'IDE_NAME=%q\n' "$IDE_NAME" > /etc/workstation-ide.env
mkdir -p /run/sshd /run/xrdp /run/workstation-session /root/Desktop /shared_home
chmod 700 /run/workstation-session
ssh-keygen -A
service dbus start
service ssh start
/usr/sbin/xrdp-sesman --nodaemon &
SESMAN=$!
/usr/sbin/xrdp --nodaemon &
XRDP=$!
trap 'kill "$SESMAN" "$XRDP" 2>/dev/null || true; wait || true' TERM INT EXIT
# Exit if either daemon dies; Kubernetes can then recreate the container.
wait -n "$SESMAN" "$XRDP"
exit 1
