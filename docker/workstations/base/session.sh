#!/usr/bin/env bash
set -euo pipefail
source /etc/workstation-ide.env
export IDE_NAME HOME=/root
export XAUTHORITY=/run/workstation-session/.Xauthority
export ICEAUTHORITY=/run/workstation-session/.ICEauthority
export XDG_CONFIG_HOME="/root/.config/actaas/$IDE_NAME"
export XDG_CACHE_HOME="/run/workstation-session/cache"
export XDG_RUNTIME_DIR=/run/workstation-session/runtime
export TERM=xterm COLORTERM=xfce4-terminal
unset DBUS_SESSION_BUS_ADDRESS SESSION_MANAGER
mkdir -p "$XDG_CONFIG_HOME/autostart" "$XDG_CACHE_HOME" "$XDG_RUNTIME_DIR"
chmod 700 "$XDG_RUNTIME_DIR"
printf '%s\n' '[Desktop Entry]' 'Type=Application' "Name=ACTaaS $IDE_NAME" \
  'Exec=/usr/local/bin/launch-ide' 'Terminal=false' \
  > "$XDG_CONFIG_HOME/autostart/actaas-ide.desktop"
cp "$XDG_CONFIG_HOME/autostart/actaas-ide.desktop" "/root/Desktop/$IDE_NAME.desktop"
chmod +x "/root/Desktop/$IDE_NAME.desktop"
exec dbus-run-session -- xfce4-session
