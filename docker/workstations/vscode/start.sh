#!/usr/bin/env bash
set -euo pipefail
: "${WORKSTATION_PASSWORD:?WORKSTATION_PASSWORD must come from a Kubernetes Secret}"
printf 'root:%s\n' "$WORKSTATION_PASSWORD" | chpasswd
unset WORKSTATION_PASSWORD

# /root is the persistent home expected by Victoria's root desktop account.
# A new PVC hides the image's dotfiles, so seed only missing configuration.
if [[ ! -e /root/.xsession ]]; then
  printf '%s\n' 'unset DBUS_SESSION_BUS_ADDRESS XDG_RUNTIME_DIR' 'exec dbus-run-session -- xfce4-session' > /root/.xsession
fi
mkdir -p /root/Desktop /root/.config/autostart /run/sshd /run/xrdp
if [[ ! -e /root/Desktop/vscode.desktop ]]; then
  printf '%s\n' '[Desktop Entry]' 'Type=Application' 'Name=Visual Studio Code' \
    'Exec=code --no-sandbox --disable-gpu --user-data-dir=/root/.config/Code /root' \
    'Icon=visual-studio-code' 'Terminal=false' > /root/Desktop/vscode.desktop
  chmod +x /root/Desktop/vscode.desktop
fi
if [[ ! -e /root/.config/autostart/vscode.desktop ]]; then
  cp /root/Desktop/vscode.desktop /root/.config/autostart/vscode.desktop
fi
ssh-keygen -A
service dbus start
service ssh start
service xrdp restart
exec sleep infinity
